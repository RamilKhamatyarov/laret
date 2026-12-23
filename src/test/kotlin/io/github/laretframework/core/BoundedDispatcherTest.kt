package io.github.laretframework.core

import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.async
import kotlinx.coroutines.awaitCancellation
import kotlinx.coroutines.cancelAndJoin
import kotlinx.coroutines.test.runTest
import kotlinx.coroutines.yield
import org.junit.jupiter.api.Test
import kotlin.test.assertEquals
import kotlin.test.assertFailsWith
import kotlin.test.assertTrue

class BoundedDispatcherTest {
    private suspend fun <T : Any> execute(indexed: Boolean, size: Int, jobs: Int, body: suspend (Int) -> T): List<T> =
        if (indexed) {
            ParallelDispatcher.executeBlocks(size, jobs, body)
        } else {
            ParallelDispatcher.executeBlocks(List(size) { index -> { body(index) } }, jobs)
        }

    @Test
    fun bothOverloadsPublishCompleteResultsInSubmissionOrder() = runTest {
        for (indexed in listOf(false, true)) {
            val results = execute(indexed, 64, 3) { index ->
                yield()
                "result-$index"
            }
            assertEquals(List(64) { "result-$it" }, results)
        }
    }

    @Test
    fun emptyWorkAndInvalidLimitsPreserveValidation() = runTest {
        for (indexed in listOf(false, true)) {
            assertEquals(emptyList(), execute(indexed, 0, 3) { error("No task should run") })
            assertFailsWith<IllegalArgumentException> { execute(indexed, 0, -1) { 0 } }
        }
        assertFailsWith<IllegalArgumentException> { ParallelDispatcher.executeBlocks(-1, 3) { it } }
    }

    @Test
    fun nullFromAnErasedCallbackIsRejectedAfterDispatch() = runTest {
        for (indexed in listOf(false, true)) {
            val nullable: suspend (Int) -> String? = { null }

            @Suppress("UNCHECKED_CAST")
            val erased = nullable as suspend (Int) -> String
            val error = assertFailsWith<IllegalStateException> { execute(indexed, 2, 1, erased) }
            assertEquals("Task result was not produced", error.message)
        }
    }

    @Test
    fun failedWorkerCancelsItsSiblingBeforeReturning() = runTest {
        for (indexed in listOf(false, true)) {
            val siblingStarted = CompletableDeferred<Unit>()
            val siblingStopped = CompletableDeferred<Unit>()
            val error = assertFailsWith<IllegalArgumentException> {
                execute(indexed, 2, 2) { index ->
                    if (index == 0) {
                        siblingStarted.await()
                        throw IllegalArgumentException("worker failed")
                    }
                    try {
                        siblingStarted.complete(Unit)
                        awaitCancellation()
                    } finally {
                        siblingStopped.complete(Unit)
                    }
                }
            }
            assertEquals("worker failed", error.message)
            assertTrue(siblingStopped.isCompleted)
        }
    }

    @Test
    fun callerCancellationStopsWorkersWithoutPublishingPartialResults() = runTest {
        for (indexed in listOf(false, true)) {
            val workerStarted = CompletableDeferred<Unit>()
            val workerStopped = CompletableDeferred<Unit>()
            val work = async {
                execute(indexed, 2, 1) {
                    if (it == 0) return@execute "first"
                    try {
                        workerStarted.complete(Unit)
                        awaitCancellation()
                    } finally {
                        workerStopped.complete(Unit)
                    }
                }
            }
            workerStarted.await()
            work.cancelAndJoin()
            assertTrue(work.isCancelled)
            assertTrue(workerStopped.isCompleted)
        }
    }
}
