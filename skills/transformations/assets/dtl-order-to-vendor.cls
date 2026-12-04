/// Rule: BestPractices_Interop_IRIS.md §5.7 "DTL: declare the transform, don't write it imperatively"
/// Validity: Still valid.
/// Severity: High.
///
/// The canonical DTL shape: `Ens.DataTransformDTL` + an `XData DTL` block.
///
/// WHY DECLARED, NOT IMPERATIVE: an `Ens.DataTransformDTL` subclass with NO `XData DTL` still
/// compiles — and the Portal's DTL editor then opens nothing (conformance CR-4). Moving the same
/// logic into a hand-written BP `OnRequest` is CR-1, a P1 finding. If a transform genuinely
/// cannot be declared, that is a design signal worth raising, not a licence to write it by hand.
///
/// ESCAPING TRAP (the commonest DTL compile failure): the body is an XData block, so it is parsed
/// as XML FIRST and ObjectScript SECOND. `&&` must be written `&amp;&amp;`, `&` as `&amp;`,
/// `<` as `&lt;`. An unescaped `&` fails with
///   "ERROR #6301: SAX XML Parser Error: expected entity name for reference"
/// and the reported line/offset points into the XData stream, NOT into this file — the numbers
/// will not match your editor. The `<if>` below uses the escaped operators. Inside a `<code>` block,
/// wrap raw ObjectScript in CDATA instead, which survives copy-paste and later edits better.
///
/// DECLARATIVE FIRST (#437): there is no `<code>` here. `Note` used to be built by one, and it is an
/// `<assign>` now with the same expression, `$select` and all: `<assign value=…>` takes any
/// ObjectScript expression, so a `<code>` that sets one property is an `<assign>` written the long way.
/// Keep `<code>` for logic no action can declare — a query, date arithmetic. Note the condition was
/// flipped to `source.PatientId=""`: the original `'=` would need `&apos;` inside a single-quoted
/// attribute, and the expression that needs no escaping is the one nobody gets wrong.
///
/// COMPILE-ORDER TRAP: the `Transform` method is built by a method GENERATOR that resolves
/// `sourceClass` and `targetClass` at generation time, so both must ALREADY BE COMPILED. Compile
/// this class in the same batch as its message classes and it can fail with
///   ERROR #5001: Error with source class 'Example.MSG.AcceptOrderReq': <CLASS DOES NOT EXIST>
///     > ERROR #5490: Error running generator for method 'Transform:Example.DT.OrderToVendor'
/// even though the class is right there in the batch. It is an ordering artefact, not a defect:
/// recompiling once the message classes exist succeeds unchanged. Compile messages first, or
/// simply compile twice.
///
/// VERIFIED BEHAVIOUR (live IRIS 2026.1, not just compiled):
///   OrderId="ORD-1", PatientId="PAT-9"  ->  VendorRef="ORD-1"  Priority="NORMAL"
///                                           Note="ref=ORD-1 pid=PAT-9"
///   OrderId="",      PatientId=""       ->  VendorRef=""       Priority="LOW"
///                                           Note="ref="
/// The second case is what proves the escaped `&amp;&amp;` really evaluates rather than merely parsing.
/// `DependsOn` added in v1.26.0, and it is not cosmetic. Measured: a DTL compiled in the SAME
/// batch as its source/target classes FAILS without it and succeeds with it, because the generated
/// Transform method needs those classes already compiled. This file had none, and when an
/// unrelated projection error aborted a batch it failed with
/// `<CLASS DOES NOT EXIST> Example.MSG.AcceptOrderReq … Ens.DTL.Transform` -- a message that names
/// neither the real cause nor this file's omission. It compiled for releases only while the batch
/// happened to reach its dependencies first.
Class Example.DT.OrderToVendor Extends Ens.DataTransformDTL [ DependsOn = (Example.MSG.AcceptOrderReq, Example.MSG.VendorOrder) ]
{

Parameter IGNOREMISSINGSOURCE = 1;

XData DTL [ XMLNamespace = "http://www.intersystems.com/dtl" ]
{
<transform sourceClass='Example.MSG.AcceptOrderReq' targetClass='Example.MSG.VendorOrder' create='new' language='objectscript'>
<assign value='source.OrderId' property='target.VendorRef' action='set'/>
<if condition='(source.OrderId="")&amp;&amp;(source.PatientId="")'>
<true>
<assign value='"LOW"' property='target.Priority' action='set'/>
</true>
<false>
<assign value='"NORMAL"' property='target.Priority' action='set'/>
</false>
</if>
<assign value='"ref="_source.OrderId_$select(source.PatientId="":"",1:" pid="_source.PatientId)' property='target.Note' action='set'/>
</transform>
}

}
