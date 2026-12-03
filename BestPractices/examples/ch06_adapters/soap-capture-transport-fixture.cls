/// Rule: BestPractices_Interop_IRIS.md §6.1.3 "XML namespace alias must literally be `urn`"
/// Validity: Verified against IRIS for Health 2026.2 — and RUN.
/// Severity: Low (vendor-specific) — but the fixture is general.
///
/// Pattern: a `%SOAP.WebClient` **Transport** that keeps the request instead of sending it, so a
/// suite can assert on the exact bytes a SOAP client or SOAP BO would put on the wire — with no
/// vendor, no WSDL and no network.
///
/// THE CONTRACT, read from `%SOAP.WebClient` on 2026.2 rather than assumed. `InvokeClient` (binary)
/// and `SOAPRequestResponse` (XML) both do:
///
///     Set transport = ..Transport          ; "" means the client itself
///     Set sc = transport.DoSOAPRequest($this, Action, OneWay, stream, .responseStream)
///
/// and, when a transport IS supplied, hand it a real `%FileBinaryStream` holding the request and an
/// empty `%GlobalBinaryStream` to fill with the reply. So any object with that one method will do:
/// it does not extend anything SOAP-specific. Set it on the client — `client.Transport = <this>` —
/// or, inside a BO, on `..Adapter.%Client.Transport`.
///
/// THE REPLY IS WRITTEN IN THE CLIENT'S TYPE NAMESPACE, and it has to be. A document/literal body
/// lives in `TYPENAMESPACE` (falling back to `NAMESPACE`); a reply in the other namespace parses as
/// `<ZSOAP>` in the client, which was measured while building this.
Class Example.Vendor.UTL.SoapCaptureTransport Extends %RegisteredObject
{

/// The request exactly as the client would have put it on the wire.
Property LastRequest As %String(MAXLEN = "");

/// How many requests went through — so a test can prove the call it asserts on really happened.
Property Calls As %Integer [ InitialExpression = 0 ];

/// The value the canned reply carries in `<GetStatusResult>`.
Property Reply As %String [ InitialExpression = "OK" ];

Method DoSOAPRequest(Client As %SOAP.WebClient, Action As %String, OneWay As %Boolean, requestStream As %BinaryStream, ByRef responseStream As %BinaryStream) As %Status
{
    Set ..Calls = ..Calls + 1
    Do requestStream.Rewind()
    Set ..LastRequest = requestStream.Read($$$MaxStringLength)
    Set tNS = $Parameter(Client, "TYPENAMESPACE")
    Set:tNS="" tNS = $Parameter(Client, "NAMESPACE")
    Do responseStream.Write("<?xml version=""1.0"" encoding=""UTF-8""?>"
        _ "<SOAP-ENV:Envelope xmlns:SOAP-ENV=""http://schemas.xmlsoap.org/soap/envelope/"">"
        _ "<SOAP-ENV:Body><GetStatusResponse xmlns=""" _ tNS _ """>"
        _ "<GetStatusResult>" _ $ZConvert(..Reply, "O", "XML") _ "</GetStatusResult></GetStatusResponse>"
        _ "</SOAP-ENV:Body></SOAP-ENV:Envelope>")
    Quit $$$OK
}

}
