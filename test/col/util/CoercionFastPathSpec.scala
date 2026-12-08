package vct.col.ast.util

import org.scalatest.flatspec.AnyFlatSpec
import vct.col.ast._
import vct.col.typerules.CoercionUtils.getAnyCoercion

class CoercionFastPathSpec extends AnyFlatSpec {
  sealed trait G

  behavior of "coercion fast paths"

  it should "reject non-values before testing type identity" in {
    val nonValue = new TNotAValue[G]()
    assert(getAnyCoercion(nonValue, nonValue).isEmpty)
    assert(getAnyCoercion(nonValue, TInt[G]()).isEmpty)
    assert(getAnyCoercion(TInt[G](), nonValue).isEmpty)
  }

  it should "retain identity and non-identity coercions" in {
    assert(getAnyCoercion(TInt[G](), TInt[G]()).exists(_.isInstanceOf[CoerceIdentity[_]]))
    assert(getAnyCoercion(TNothing[G](), TInt[G]()).exists(_.isInstanceOf[CoerceNothingSomething[_]]))
    assert(getAnyCoercion(TInt[G](), TAny[G]()).exists(_.isInstanceOf[CoerceSomethingAny[_]]))
  }
}
