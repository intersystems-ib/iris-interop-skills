/// Rule: BestPractices_Interop_IRIS.md §6.1.3 "XML namespace alias must literally be `urn`"
/// Validity: Verified against IRIS for Health 2026.2 — and RUN.
/// Severity: Low (vendor-specific).
///
/// Pattern: the shape where `%AddEnvelopeNamespace(ns, "urn")` WORKS. A stand-in for the wizard's
/// output for a schema with `elementFormDefault="unqualified"` — the wizard writes
/// `Parameter ELEMENTQUALIFIED = 0` — and a type namespace distinct from the service namespace.
///
/// MEASURED, request captured by `soap-capture-transport-fixture.cls`:
///
///     nothing registered                    <types:GetStatus><code>X1</code></types:GetStatus>
///     "urn" registered for TYPENAMESPACE    <urn:GetStatus><code>X1</code></urn:GetStatus>
///     "urn" registered for NAMESPACE        <types:GetStatus> -- declared, unused: wrong namespace
///     the NEXT call, nothing re-registered  <types:GetStatus> -- the registration lasted one call
///
/// An unqualified body is written with a prefix because the wrapper is not in the default namespace
/// — IRIS invents `types` for it. Register `urn` first and that prefix is used instead. Children stay
/// unprefixed (`<code>`), which is right: unqualified means local elements carry no namespace. This
/// is exactly the request SoapUI shows for such a WSDL, which is where a vendor's "it must say
/// `urn:`" usually comes from.
///
/// THE PREFIX MUST BIND THE TYPE NAMESPACE. The body element lives in `TYPENAMESPACE` (falling back
/// to `NAMESPACE` when that is unset), so registering `urn` for `NAMESPACE` on this class changes
/// nothing — row three above.
///
/// DO NOT GET HERE BY SUBCLASSING. Flipping `ELEMENTQUALIFIED` on a qualified client is wrong anyway
/// (it moves every child element out of the vendor namespace), but the mechanical trap is worth
/// knowing: a subclass of a generated client that only overrides a parameter fails EVERY call with
/// `<CLASS DOES NOT EXIST> <Subclass>.GetStatus` — the web-method descriptor classes are generated
/// only for methods the class itself defines. Patch the generated class in place, tagged (§6.1.7).
Class Example.Vendor.WSC.UrnStatusUnqualified Extends %SOAP.WebClient [ ProcedureBlock ]
{

Parameter LOCATION = "http://vendor.example.org/status";

Parameter NAMESPACE = "urn:example:vendor:status";

Parameter TYPENAMESPACE = "urn:example:vendor:types";

Parameter ELEMENTQUALIFIED = 0;

Parameter SERVICENAME = "StatusService";

Parameter SOAPVERSION = 1.1;

Method GetStatus(code As %String) As %String [ Final, ProcedureBlock = 1, SoapBindingStyle = document, SoapBodyUse = literal, WebMethod ]
{
    Quit ..WebMethod("GetStatus").Invoke($this, "urn:example:vendor:status/GetStatus", .code)
}

}
