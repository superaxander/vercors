package vct.test.integration.helper

import java.util.concurrent.atomic.AtomicBoolean
import scala.jdk.CollectionConverters._

/** A last-resort deadline for verification tests, including unresponsive native solvers.
  *
  * ScalaTest's failAfter uses DoNotSignal by default and cannot stop a stuck test.
  * A Java thread cannot safely terminate arbitrary verifier code either, so on expiry
  * this watchdog terminates the test JVM. This fails the whole shard, rather than
  * pretending the timed-out test passed or continuing with corrupted shared state.
  */
object HardTestTimeout {
  private val TimeoutExitCode = 124

  def apply[A](millis: Long, description: String)(body: => A): A = {
    require(millis > 0)
    val finished = new AtomicBoolean(false)
    val testThread = Thread.currentThread()
    val watchdog = new Thread(() => {
      try {
        Thread.sleep(millis)
        if (finished.compareAndSet(false, true)) {
          try {
            System.err.println(s"HARD TEST TIMEOUT after ${millis}ms: $description")
            System.err.println(s"Test thread: ${testThread.getName} (${testThread.getState})")
            testThread.getStackTrace.foreach(frame => System.err.println(s"  at $frame"))
            val children = ProcessHandle.current().descendants().iterator().asScala.toVector
            System.err.println(s"Terminating ${children.size} descendant processes before exiting the test JVM.")
            children.reverseIterator.foreach(_.destroy())
            Thread.sleep(500)
            children.reverseIterator.filter(_.isAlive).foreach(_.destroyForcibly())
          } catch {
            case e: Throwable =>
              System.err.println(s"Timeout cleanup failed: $e")
          } finally {
            System.err.flush()
            Runtime.getRuntime.halt(TimeoutExitCode)
          }
        }
      } catch {
        case _: InterruptedException => () // Test finished before its deadline.
      }
    }, "vercors-hard-test-timeout")
    watchdog.setDaemon(true)
    watchdog.start()
    try body
    finally {
      if (finished.compareAndSet(false, true)) watchdog.interrupt()
    }
  }
}
