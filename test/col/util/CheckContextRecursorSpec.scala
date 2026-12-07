package vct.col.ast.util

import org.scalatest.flatspec.AnyFlatSpec
import vct.col.ast.Block
import vct.col.check.CheckContext
import vct.col.origin.{DiagnosticOrigin, Origin}

class CheckContextRecursorSpec extends AnyFlatSpec {
  sealed trait G
  implicit val o: Origin = DiagnosticOrigin

  behavior of "the default check context recursor"

  it should "share the child context in checks while preserving traversal order" in {
    val first = Block[G](Nil)
    val second = Block[G](Nil)
    val parent = Block[G](Seq(first, second))
    val seen = parent.checkContextRecursor(CheckContext[G](), (ctx, node) => (ctx, node))
    assert(seen.map(_._2) == Seq(first, second))
    assert(seen.head._1 eq seen(1)._1)
  }

  it should "retain separate contexts while resolving mutable nodes" in {
    val parent = Block[G](Seq(Block[G](Nil), Block[G](Nil)))
    val seen = parent.checkContextRecursor(
      CheckContext[G](inResolution = true),
      (ctx, _) => ctx,
    )
    assert(!(seen.head eq seen(1)))
  }
}
