package vct.test.integration.helper

import org.scalatest.funsuite.AnyFunSuite

import java.nio.file.Files
import java.util.concurrent.TimeUnit

/** Executed in a separate JVM so the timeout cannot terminate the test runner. */
object HardTestTimeoutProbe {
  def main(args: Array[String]): Unit = {
    if (args(0) == "child") {
      Thread.sleep(60000)
    } else {
      val javaExe = java.nio.file.Paths.get(System.getProperty("java.home"), "bin", if (System.getProperty("os.name").startsWith("Windows")) "java.exe" else "java").toString
      val child = new ProcessBuilder(
        javaExe, "-cp", System.getProperty("java.class.path"),
        "vct.test.integration.helper.HardTestTimeoutProbe", "child",
      ).start()
      Files.writeString(java.nio.file.Paths.get(args(0)), child.pid().toString)
      HardTestTimeout(1000, "deliberately stuck verification") {
        Thread.sleep(60000)
      }
    }
  }
}

class HardTestTimeoutSpec extends AnyFunSuite {
  test("completed and failed bodies preserve their result") {
    assert(HardTestTimeout(5000, "success") { 42 } == 42)
    val failure = new IllegalArgumentException("expected")
    assert(intercept[IllegalArgumentException] {
      HardTestTimeout(5000, "failure") { throw failure }
    } eq failure)
  }

  test("a stuck test exits the JVM and terminates its child") {
    val dir = Files.createTempDirectory("hard-test-timeout")
    val pidFile = dir.resolve("child.pid")
    val output = dir.resolve("output.log")
    val javaExe = java.nio.file.Paths.get(System.getProperty("java.home"), "bin", if (System.getProperty("os.name").startsWith("Windows")) "java.exe" else "java").toString
    val probe = new ProcessBuilder(
      javaExe, "-cp", System.getProperty("java.class.path"),
      "vct.test.integration.helper.HardTestTimeoutProbe", pidFile.toString,
    ).redirectErrorStream(true).redirectOutput(output.toFile).start()
    try {
      assert(probe.waitFor(15, TimeUnit.SECONDS), "watchdog did not terminate the probe")
      assert(probe.exitValue() == 124)
      val log = Files.readString(output)
      assert(log.contains("HARD TEST TIMEOUT"))
      assert(log.contains("deliberately stuck verification"))
      val pid = Files.readString(pidFile).trim.toLong
      val deadline = System.nanoTime() + TimeUnit.SECONDS.toNanos(5)
      while (ProcessHandle.of(pid).isPresent && ProcessHandle.of(pid).get().isAlive && System.nanoTime() < deadline)
        Thread.sleep(50)
      assert(!ProcessHandle.of(pid).isPresent || !ProcessHandle.of(pid).get().isAlive, s"child $pid survived timeout")
    } finally {
      if (probe.isAlive) probe.destroyForcibly()
      if (Files.exists(pidFile)) {
        val pid = Files.readString(pidFile).trim.toLong
        ProcessHandle.of(pid).ifPresent(p => p.destroyForcibly())
      }
      Files.deleteIfExists(output)
      Files.deleteIfExists(pidFile)
      Files.deleteIfExists(dir)
    }
  }
}
