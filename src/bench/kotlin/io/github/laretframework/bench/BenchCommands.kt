package io.github.laretframework.bench

import io.github.laretframework.core.CommandPipeline
import io.github.laretframework.core.ParallelDispatcher
import io.github.laretframework.core.SignalPhaseProbe
import io.github.laretframework.dsl.GroupBuilder
import io.github.laretframework.watch.GlobMatcher
import io.github.laretframework.watch.LiveWatchSession
import kotlinx.coroutines.*
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.flow
import java.io.BufferedReader
import java.io.File
import java.io.InputStreamReader
import java.nio.file.Path
import java.util.concurrent.CountDownLatch
import java.util.concurrent.atomic.AtomicInteger
import java.util.concurrent.atomic.AtomicIntegerArray
import java.util.concurrent.atomic.AtomicLong
import kotlin.time.DurationUnit
import kotlin.time.toDuration

/**
 * Payloads for the concurrency benchmark suite. See the
 * `concurrency-benchmark-suite` ADR.
 *
 * They live in the `bench` source set with [buildBenchApp], so none of this
 * ships in the published library jar. They are real commands all the same:
 * they run through `CommandRunner`, the middleware chain and the per-run
 * `CancellationScope`, which is precisely what the benchmark is measuring. A
 * harness that called the primitives directly would measure the primitives,
 * not the framework.
 *
 * Each command prints one machine-readable summary line of `key=value` pairs,
 * identical in shape across all five benchmark targets.
 */
object BenchCommands {

    fun register(group: GroupBuilder) {
        runtime(group)
        fanout(group)
        storm(group)
        pipeline(group)
        cancel(group)
        emit(group)
        filter(group)
        count(group)
    }

    /**
     * Reports what the binary runs on. A native image answers with the GraalVM
     * that built it, which the harness records as provenance because the binary
     * is often built in a different job from the one that measures it.
     */
    private fun runtime(group: GroupBuilder) {
        group.command(name = "runtime", description = "Report the runtime this binary runs on") {
            hidden()
            action {
                val vm = System.getProperty("java.vm.name").orEmpty().replace(' ', '_')
                val vendorVersion = System.getProperty("java.vendor.version").orEmpty().replace(' ', '_')
                val version = System.getProperty("java.version").orEmpty()
                val runtime = Runtime.getRuntime()
                val corePoolOverride = System.getProperty("kotlinx.coroutines.scheduler.core.pool.size", "unset")
                println(
                    "runtime vm=$vm vendor_version=$vendorVersion java=$version " +
                        "processors=${runtime.availableProcessors()} max_heap_bytes=${runtime.maxMemory()} " +
                        "coroutine_core_pool_override=$corePoolOverride",
                )
            }
        }
    }

    /** Scenario A: fan out N independent units of work, join them, aggregate. */
    private fun fanout(group: GroupBuilder) {
        group.command(name = "fanout", description = "Dispatch N concurrent tasks and aggregate their results") {
            hidden()
            option("t", "tasks", "How many tasks to dispatch", "1000", true)
            option("j", "jobs", "Concurrency limit; 0 dispatches all at once", "0", true)
            option("d", "diagnostics", "Time dispatch and verify per-task execution", "", false)

            action { ctx ->
                val tasks = ctx.optionInt("tasks").coerceAtLeast(0)
                val jobs = ctx.optionInt("jobs").coerceAtLeast(0)

                val probe = if (ctx.optionBool("diagnostics")) FanoutProbe(tasks) else null
                val results = runBlocking {
                    if (probe == null) {
                        ParallelDispatcher.executeBlocks(tasks, maxJobs = jobs, block = ::fanoutTask)
                    } else {
                        val started = System.nanoTime()
                        ParallelDispatcher.executeBlocks(tasks, maxJobs = jobs, block = probe::execute).also {
                            probe.dispatchNanos = System.nanoTime() - started
                        }
                    }
                }

                val diagnostics = probe?.summary().orEmpty()
                println("fanout tasks=$tasks jobs=$jobs completed=${results.size} sum=${results.sum()}$diagnostics")
            }
        }
    }

    private suspend fun fanoutTask(index: Int): Long {
        yield()
        return index + 1L
    }

    private class FanoutProbe(private val tasks: Int) {
        private val visits = AtomicIntegerArray(tasks)
        private val active = AtomicInteger()
        private val peak = AtomicInteger()
        var dispatchNanos = 0L

        suspend fun execute(index: Int): Long {
            visits.incrementAndGet(index)
            peak.accumulateAndGet(active.incrementAndGet(), ::maxOf)
            return try {
                fanoutTask(index)
            } finally {
                active.decrementAndGet()
            }
        }

        fun summary(): String =
            " dispatch_ns=$dispatchNanos peak_active=${peak.get()} exactly_once=${(0 until tasks).all {
                visits[it] == 1
            }}"
    }

    /** Scenario B: flood the debouncer and verify it coalesces to a single run. */
    private fun storm(group: GroupBuilder) {
        group.command(name = "storm", description = "Fire an event storm and count the runs it coalesces into") {
            hidden()
            option("e", "events", "How many events to fire", "10000", true)
            option("w", "window", "Milliseconds to spread the events over", "50", true)
            option("d", "debounce", "Debounce window in milliseconds", "150", true)

            action { ctx ->
                val events = ctx.optionInt("events").coerceAtLeast(0)
                val windowMillis = ctx.optionInt("window").toLong().coerceAtLeast(0)
                val debounceMillis = ctx.optionInt("debounce").toLong().coerceAtLeast(1)

                val runs = AtomicInteger(0)
                val emitted = AtomicLong(0)
                val lastEmitNanos = AtomicLong(0)
                val firstRunNanos = AtomicLong(0)

                val session = LiveWatchSession(
                    matcher = GlobMatcher(listOf("*.txt")),
                    runner = {
                        firstRunNanos.compareAndSet(0, System.nanoTime())
                        runs.incrementAndGet()
                        0
                    },
                    debounceMillis = debounceMillis,
                    runOnStart = false,
                )
                val summary = runBlocking {
                    session.run(stormFlow(events, windowMillis, debounceMillis, emitted, lastEmitNanos))
                }

                val settleMillis = if (firstRunNanos.get() == 0L) {
                    -1.0
                } else {
                    (firstRunNanos.get() - lastEmitNanos.get()) / NANOS_PER_MILLI
                }
                println(
                    "storm events=${emitted.get()} window=$windowMillis debounce=$debounceMillis " +
                        "runs=${runs.get()} restarts=${summary.restarts} " +
                        "settle_ms=${"%.3f".format(java.util.Locale.ROOT, settleMillis)}",
                )
            }
        }
    }

    /**
     * Emits [events] paths as fast as the collector accepts them, then stays
     * open long enough for the debounce to fire, so the coalesced run is
     * observed rather than being forced out by the flow completing.
     */
    private fun stormFlow(
        events: Int,
        windowMillis: Long,
        debounceMillis: Long,
        emitted: AtomicLong,
        lastEmitNanos: AtomicLong,
    ): Flow<Path> = flow {
        val started = System.nanoTime()
        repeat(events) { index ->
            emit(Path.of("storm-$index.txt"))
            emitted.incrementAndGet()
        }
        lastEmitNanos.set(System.nanoTime())
        val spentMillis = (System.nanoTime() - started) / 1_000_000
        if (spentMillis < windowMillis) {
            delay(
                windowMillis.toDuration(
                    DurationUnit.MILLISECONDS,
                ) - spentMillis.toDuration(DurationUnit.MILLISECONDS),
            )
        }
        delay(debounceMillis.toDuration(DurationUnit.MILLISECONDS) * 2 + QUIET_TAIL_MILLIS)
    }

    /** Scenario C: three concurrent stages over a bounded pipe. */
    private fun pipeline(group: GroupBuilder) {
        group.command(name = "pipeline", description = "Run a three-stage streaming pipeline over N lines") {
            hidden()
            option("l", "lines", "How many lines stage one emits", "100000", true)
            option("p", "pattern", "Substring stage two keeps", "7", true)
            option("b", "buffered", "Use the sequential buffered pipeline instead", "", false)

            action { ctx ->
                val app = ctx.app ?: return@action
                val lines = ctx.optionInt("lines").coerceAtLeast(0)
                val pattern = ctx.option("pattern")

                val stages = listOf(
                    arrayOf("bench", "emit", "--count", lines.toString()),
                    arrayOf("bench", "filter", "--pattern", pattern),
                    arrayOf("bench", "count"),
                )
                val pipeline = CommandPipeline(app)

                if (ctx.optionBool("buffered")) {
                    val result = pipeline.executeResult(stages)
                    println(
                        "pipeline lines=$lines mode=buffered stages=${result.completedStages} kept=${result.output.trim()}",
                    )
                    return@action
                }

                val sink = java.io.ByteArrayOutputStream()
                val result = pipeline.executeStreamingResult(stages, sink)
                println(
                    "pipeline lines=$lines mode=streaming stages=${result.completedStages} " +
                        "kept=${sink.toString(Charsets.UTF_8).trim()}",
                )
            }
        }
    }

    /** Scenario D: many workers, cleanup hooks, and a signal arriving mid-flight. */
    private fun cancel(group: GroupBuilder) {
        group.command(name = "cancel", description = "Spawn N workers and wait to be cancelled") {
            hidden()
            option("w", "workers", "How many background workers to spawn", "500", true)
            option("m", "marker", "File recording cleanup order, one index per line", "", true)
            option("s", "seconds", "Give up after this long if no signal arrives", "30", true)
            option("d", "diagnostics", "Report target-side cancellation phase durations", "", false)

            action { ctx ->
                val workers = ctx.optionInt("workers").coerceAtLeast(0)
                val marker = ctx.option("marker")
                val timeoutSeconds = ctx.optionInt("seconds").coerceAtLeast(1)
                if (ctx.optionBool("diagnostics")) {
                    ctx.scope.signalPhaseProbe = SignalPhaseProbe { signal, toCancel, toCleanup ->
                        System.err.println(
                            "cancel_phase signal=$signal observed_to_cancel_ns=$toCancel cancel_to_cleanup_ns=$toCleanup",
                        )
                    }
                }

                val ticks = AtomicLong(0)
                val cleanupOrder = java.util.Collections.synchronizedList(mutableListOf<Int>())
                val allCleaned = CountDownLatch(1)

                val scope = CoroutineScope(ctx.scope.coroutineContext)
                repeat(workers) { index ->
                    scope.launch {
                        while (true) {
                            ticks.incrementAndGet()
                            yield()
                        }
                    }
                    ctx.onShutdown {
                        cleanupOrder += index
                        if (cleanupOrder.size == workers) {
                            if (marker.isNotBlank()) {
                                File(marker).writeText(cleanupOrder.joinToString("\n", postfix = "\n"))
                            }
                            allCleaned.countDown()
                        }
                    }
                }

                println("cancel workers=$workers pid=${ProcessHandle.current().pid()} ready=true")
                System.out.flush()

                allCleaned.await(timeoutSeconds.toLong(), java.util.concurrent.TimeUnit.SECONDS)
                System.err.println("cancel ticks=${ticks.get()} cleaned=${cleanupOrder.size}")
            }
        }
    }

    /** Pipeline stage one. */
    private fun emit(group: GroupBuilder) {
        group.command(name = "emit", description = "Emit N numbered lines on stdout") {
            hidden()
            option("c", "count", "How many lines", "1000", true)
            action { ctx ->
                repeat(ctx.optionInt("count").coerceAtLeast(0)) { index -> println("line-$index") }
            }
        }
    }

    /** Pipeline stage two. */
    private fun filter(group: GroupBuilder) {
        group.command(name = "filter", description = "Pass through stdin lines containing a substring") {
            hidden()
            option("p", "pattern", "Substring to keep", "", true)
            action { ctx ->
                val needle = ctx.option("pattern")
                BufferedReader(InputStreamReader(System.`in`, Charsets.UTF_8)).forEachLine { line ->
                    if (needle.isEmpty() || needle in line) println(line)
                }
            }
        }
    }

    /** Pipeline stage three. */
    private fun count(group: GroupBuilder) {
        group.command(name = "count", description = "Count the lines arriving on stdin") {
            hidden()
            action {
                var seen = 0
                BufferedReader(InputStreamReader(System.`in`, Charsets.UTF_8)).forEachLine { seen++ }
                println(seen)
            }
        }
    }

    /** Quiet time after the storm, so the debounce fires before the flow closes. */
    private val QUIET_TAIL_MILLIS = 100.toDuration(DurationUnit.MILLISECONDS)

    private const val NANOS_PER_MILLI = 1_000_000.0
}
