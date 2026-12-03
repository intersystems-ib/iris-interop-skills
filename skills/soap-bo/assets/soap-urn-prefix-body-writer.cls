/// Rule: BestPractices_Interop_IRIS.md §6.1.3 "XML namespace alias must literally be `urn`"
/// Validity: Verified against IRIS for Health 2026.2 — and RUN.
/// Severity: Low (vendor-specific).
///
/// Pattern: the remedy for a QUALIFIED client, where registering the prefix is not enough (see
/// the bank's `soap-urn-prefix-client-fixture.cls`). `%SOAP.WebBase` has a documented hook, the `WriteSOAPBodyMethod`
/// property: name a method and the client calls it to write the body instead of exporting the
/// descriptor. Measured, this class sends
///
///     <SOAP-ENV:Body><urn:GetStatus xmlns:urn="urn:example:vendor:status"><urn:code>X&amp;1</urn:code></urn:GetStatus>
///
/// — every element prefixed, which is the only way to get `<urn:code>` from a qualified schema.
///
/// THE DOCUMENTED SIGNATURE IS WRONG, and following it fails every call. The `%SOAP.WebBase` doc
/// comment gives the override as
///
///     Method override(proxy As %SOAP.ProxyDescriptor, tag As %String)
///
/// with no return type. `WriteSOAPMessage` actually calls it as
///
///     Set sc = $method($this, ..WriteSOAPBodyMethod, body, tag)
///
/// so a method declared as documented raises `<COMMAND> Function must return a value` inside
/// `WriteSOAPMessage+42^%SOAP.WebBase` on the first call — measured on 2026.2. Declare it
/// `As %Status` and `Quit $$$OK`.
///
/// THE COST, stated rather than hidden: you now write the body by hand, so every argument is yours to
/// escape (`$ZConvert(…, "O", "XML")` — `X&1` goes out as `X&amp;1`) and every element yours to name.
/// Use this only when the vendor rejects the qualified form, and only for the operations it rejects.
///
/// SET IT INSIDE THE OPERATION AND CLEAR IT AFTERWARDS, as the doc comment's own example does: the
/// property is not reset by the client between calls, and the writer below knows how to write
/// `GetStatus` and nothing else, so a value left behind would make the next operation on the same
/// client send a `GetStatus` body.
Class Example.Vendor.WSC.UrnStatusUrnBody Extends %SOAP.WebClient [ ProcedureBlock ]
{

Parameter LOCATION = "http://vendor.example.org/status";

Parameter NAMESPACE = "urn:example:vendor:status";

Parameter SERVICENAME = "StatusService";

Parameter SOAPVERSION = 1.1;

/// <initials>20261203: writes its own body so every element carries the `urn:` prefix (§6.1.3).
Method GetStatus(code As %String) As %String [ Final, ProcedureBlock = 1, SoapBindingStyle = document, SoapBodyUse = literal, WebMethod ]
{
    Set ..WriteSOAPBodyMethod = "WriteUrnBody"
    Try {
        Set tResult = ..WebMethod("GetStatus").Invoke($this, "urn:example:vendor:status/GetStatus", .code)
    }
    Catch tEx {
        Set ..WriteSOAPBodyMethod = ""
        Throw tEx
    }
    Set ..WriteSOAPBodyMethod = ""
    Quit tResult
}

/// <initials>20261203: added -- the body writer GetStatus names (§6.1.3). Re-add it on regeneration.
/// Called by `WriteSOAPMessage` in place of the descriptor's own export. MUST return a %Status.
Method WriteUrnBody(proxy As %SOAP.ProxyDescriptor, tag As %String) As %Status
{
    Write "<urn:", tag, " xmlns:urn=""", ..#NAMESPACE, """>"
    Write "<urn:code>", $ZConvert(proxy.code, "O", "XML"), "</urn:code>"
    Write "</urn:", tag, ">"
    Quit $$$OK
}

}
