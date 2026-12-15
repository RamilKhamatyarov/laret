/*
 * rusage_exec: run a command and report its exit, peak RSS and elapsed time.
 *
 *   rusage_exec <result-file> <command> [args...]
 *
 * Why this exists: the kernel folds a process's pre-exec memory into the
 * ru_maxrss it reports after exec. A child forked from the Python harness
 * starts as a copy of the interpreter, so every target smaller than Python
 * (about 12.5 MiB) would read as exactly that. Forking from this tiny process
 * instead lowers that floor to this helper's own footprint, which is well
 * below any real target.
 *
 * The target inherits this process's CPU affinity. SIGINT and SIGTERM are
 * ignored here, because the harness signals the whole process group, but reset
 * to their defaults in the child before exec, since an ignored disposition
 * would otherwise be inherited by the target.
 */
#define _GNU_SOURCE
#include <errno.h>
#include <signal.h>
#include <stdio.h>
#include <sys/prctl.h>
#include <sys/resource.h>
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>

static long long now_ns(void) {
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return (long long) ts.tv_sec * 1000000000LL + ts.tv_nsec;
}

/* After the target exits its orphans become our children, even if they
 * created new sessions. Kill and reap one generation at a time. */
static int reap_descendants(void) {
    for (;;) {
        pid_t reaped = waitpid(-1, NULL, WNOHANG);
        if (reaped > 0) continue;
        if (reaped < 0 && errno == EINTR) continue;
        if (reaped < 0) return errno == ECHILD ? 0 : -1;

        FILE *children = fopen("/proc/thread-self/children", "r");
        if (!children) return -1;
        int pid;
        int found = fscanf(children, "%d", &pid);
        int read_error = ferror(children);
        fclose(children);
        if (found == EOF && !read_error) continue;
        if (found != 1 || pid <= 0) return -1;
        if (kill(pid, SIGKILL) < 0 && errno != ESRCH) return -1;
        do {
            reaped = waitpid(pid, NULL, 0);
        } while (reaped < 0 && errno == EINTR);
        if (reaped < 0) return -1;
    }
}

int main(int argc, char **argv) {
    if (argc < 3) {
        fprintf(stderr, "usage: rusage_exec <result-file> <command> [args...]\n");
        return 2;
    }

    signal(SIGINT, SIG_IGN);
    signal(SIGTERM, SIG_IGN);
    sigset_t notifications, previous;
    sigemptyset(&notifications);
    sigaddset(&notifications, SIGUSR1);
    sigaddset(&notifications, SIGCHLD);
    if (sigprocmask(SIG_BLOCK, &notifications, &previous) < 0 ||
        prctl(PR_SET_CHILD_SUBREAPER, 1L, 0L, 0L, 0L) < 0) {
        perror("cannot supervise benchmark children");
        return 2;
    }

    long long started = now_ns();
    pid_t child = fork();
    if (child < 0) {
        perror("fork");
        return 2;
    }
    if (child == 0) {
        /* Python blocks the supervisor's stop signal before starting us. */
        sigdelset(&previous, SIGUSR1);
        sigprocmask(SIG_SETMASK, &previous, NULL);
        signal(SIGINT, SIG_DFL);
        signal(SIGTERM, SIG_DFL);
        execvp(argv[2], &argv[2]);
        perror("execvp");
        _exit(127);
    }

    int status = 0;
    struct rusage usage;
    for (;;) {
        pid_t done = wait4(child, &status, WNOHANG, &usage);
        if (done == child) break;
        if (done < 0 && errno == EINTR) continue;
        if (done < 0) {
            perror("wait4");
            return 2;
        }
        int notification = sigwaitinfo(&notifications, NULL);
        if (notification == SIGUSR1) kill(child, SIGKILL);
        if (notification < 0 && errno != EINTR) {
            perror("sigwaitinfo");
            return 2;
        }
    }
    long long reaped_at = now_ns();
    if (reap_descendants() < 0) {
        perror("cannot reap benchmark descendants");
        return 2;
    }

    int code = WIFEXITED(status) ? WEXITSTATUS(status) : 128 + WTERMSIG(status);
    FILE *out = fopen(argv[1], "w");
    if (out == NULL) {
        perror("fopen");
        return 2;
    }
    /* Linux reports ru_maxrss in kilobytes. */
    fprintf(out, "exit=%d maxrss_kb=%ld elapsed_ns=%lld reaped_ns=%lld\n",
            code, usage.ru_maxrss, reaped_at - started, reaped_at);
    if (fclose(out) != 0) {
        perror("cannot write benchmark result");
        unlink(argv[1]);
        return 2;
    }
    return code;
}
