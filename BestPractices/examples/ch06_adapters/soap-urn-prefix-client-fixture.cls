/// Rule: BestPractices_Interop_IRIS.md §6.1.3 "XML namespace alias must literally be `urn`"
/// Validity: Verified against IRIS for Health 2026.2 — and RUN.
/// Severity: Low (vendor-specific).
///
/// Pattern: the CONTROL. A stand-in for what the SOAP Wizard emits for one document/literal operation
/// of a schema with `elementFormDefault="qualified"` — the wizard's default shape, no
/// `ELEMENTQUALIFIED` parameter. Hand-written so the bank compiles it without a WSDL.
///
/// WHAT IT SENDS, captured by `soap-capture-transport-fixture.cls`:
///
///     <SOAP-ENV:Body><GetStatus xmlns="urn:example:vendor:status"><code>A1</code></GetStatus>
///
/// The body element is in the vendor namespace through a DEFAULT namespace declaration, with no
/// prefix. (The `s` the skill used to blame is the XML Schema prefix on the Envelope — `xmlns:s=` —
/// and has nothing to do with the body.) That is correct XML; a vendor parser that matches on the
/// literal string `urn:` still rejects it.
///
/// AND `%AddEnvelopeNamespace(ns, "urn")` DOES NOT CHANGE IT ON THIS CLASS. Measured: the Envelope
/// gains `xmlns:urn='urn:example:vendor:status'`, and the body is byte-identical — the prefix is
/// DECLARED and never USED. `%SOAP.WebBase.BeginSOAPEnvelope` ends by setting
/// `namespaces.DefaultNamespace = typeNamespace`, and an element-qualified body is written in the
/// default namespace whatever prefixes exist. On a qualified client the prefix needs the body writer
/// in the `soap-bo` skill's `assets/soap-urn-prefix-body-writer.cls`.
Class Example.Vendor.WSC.UrnStatusClient Extends %SOAP.WebClient [ ProcedureBlock ]
{

Parameter LOCATION = "http://vendor.example.org/status";

Parameter NAMESPACE = "urn:example:vendor:status";

Parameter SERVICENAME = "StatusService";

Parameter SOAPVERSION = 1.1;

Method GetStatus(code As %String) As %String [ Final, ProcedureBlock = 1, SoapBindingStyle = document, SoapBodyUse = literal, WebMethod ]
{
    Quit ..WebMethod("GetStatus").Invoke($this, "urn:example:vendor:status/GetStatus", .code)
}

}
