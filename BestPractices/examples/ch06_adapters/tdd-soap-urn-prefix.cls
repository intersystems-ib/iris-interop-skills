/// Rule: BestPractices_Interop_IRIS.md §6.1.3 "XML namespace alias must literally be `urn`"
/// Validity: Verified against IRIS for Health 2026.2 — and RUN.
/// Severity: Low (vendor-specific) — but the BO's failure is silent after the first message.
///
/// Pattern: the oracle for §6.1.3. Every assertion is on the BYTES a client would put on the wire,
/// captured by `soap-capture-transport-fixture.cls` — no vendor, no WSDL, no network.
///
/// WHAT §6.1.3 SAID BEFORE THIS, and why it needed an oracle rather than a tidier sentence: "instantiate
/// the SOAP client manually so the namespace prefix can be set explicitly before invocation." It named
/// an outcome and no mechanism. The coverage map recorded it as unresolved ("do not write a sample on a
/// guess"). Resolved against `%SOAP.WebBase` / `%SOAP.WebClient` on 2026.2:
///
///     the call            client.%AddEnvelopeNamespace(<type namespace>, "urn")
///     it lasts            ONE call -- InvokeClient ends with Set ..NamespacesOut = ""
///     it is USED          only on an element-UNQUALIFIED client (ELEMENTQUALIFIED = 0)
///     on a qualified one  declared on the Envelope, body unchanged -- write the body yourself
///     the body hook       WriteSOAPBodyMethod, whose documented signature omits the %Status it needs
///
/// The BO that applies it is the soap-bo skill's `assets/soap-bo-urn-prefix.cls`
/// (`Example.Vendor.BO.UrnStatus`), and the qualified-client remedy is its
/// `assets/soap-urn-prefix-body-writer.cls` (`Example.Vendor.WSC.UrnStatusUrnBody`); this suite runs both.
///
/// RUN AND MUTATION-CHECKED on 2026.2 Build 221U. Each mutant was put into IRIS ONLY -- the files on
/// disk were never written, and their hashes were compared before and after -- then the suite re-run
/// and the original put back:
///
///     as shipped                                               12 methods, 0 failed
///     BO registers the prefix once, in OnInit                  1 failed -- TestBoPrefixesEveryMessage,
///                                                              on MESSAGE 2: `<types:GetStatus>`
///     BO registers it for NAMESPACE, not TYPENAMESPACE         1 failed -- the same test, on message 1
///     the unqualified client made qualified                    4 failed -- every unqualified test + the BO
///     the body writer declared as documented (no %Status)      3 failed -- two <COMMAND> runtime errors
///                                                              + TestBodyWriterReturnsAStatus
///     the BO refuses a qualified client                        1 failed -- TestBoIsHarmlessOnAQualifiedClient
///     control: an equivalent rewrite of the namespace fallback 0 failed
///     restored                                                 12 methods, 0 failed
///
/// Mutation 1 is the reason the BO test calls OnInit() and sends THREE messages: a registration made
/// at job start is correct for exactly one message, so a one-message test passes it.
///
/// HOW TO RUN IT -- one compiled class per call:
///     iris_test(pattern="Example.Tests.SoapUrnPrefix", namespace="<NS>")
Class Example.Tests.SoapUrnPrefix Extends %UnitTest.TestProduction
{

Parameter PRODUCTION = "Example.Productions.CensoIntake";

/// %New() on an Ens.BusinessOperation subclass needs a config name -- §6.14 measured that the
/// argument-less form silently returns "".
Parameter CONFIGNAME = "BO.UrnStatus";

Parameter SERVICENS = "urn:example:vendor:status";

Parameter TYPENS = "urn:example:vendor:types";

/// No production is needed: the transport stands in for the vendor. The inherited TestControl would
/// start and then STOP the named production.
Method TestControl() As %Status
{
    Quit $$$OK
}

/// A client of class pClass whose requests are captured instead of sent.
ClassMethod Client(pClass As %String, Output pTransport As Example.Vendor.UTL.SoapCaptureTransport) As %SOAP.WebClient [ Private ]
{
    Set tClient = $ClassMethod(pClass, "%New")
    Set pTransport = ##class(Example.Vendor.UTL.SoapCaptureTransport).%New()
    Set tClient.Transport = pTransport
    Quit tClient
}

/// The SOAP Body's content: what sits between <SOAP-ENV:Body> and </SOAP-ENV:Body>.
ClassMethod Body(pRequest As %String) As %String [ Private ]
{
    Quit $Piece($Piece(pRequest, "<SOAP-ENV:Body>", 2), "</SOAP-ENV:Body>", 1)
}

/// The SOAP Envelope's start tag, which carries every namespace declaration.
ClassMethod Envelope(pRequest As %String) As %String [ Private ]
{
    Quit $Piece($Piece(pRequest, "<SOAP-ENV:Envelope", 2), ">", 1)
}

/// POSITIVE CONTROL. The transport really sees the call and the reply really comes back, so every
/// later assertion about the request is about a request that was made.
Method TestTransportCapturesTheRequest()
{
    Set tClient = ..Client("Example.Vendor.WSC.UrnStatusClient", .tT)
    Set tT.Reply = "GREEN"
    Set tResult = tClient.GetStatus("A1")
    Do $$$AssertEquals(tT.Calls, 1, "exactly one request went through the transport")
    Do $$$AssertTrue(..Body(tT.LastRequest) [ "<code>A1</code>", "the captured body carries the argument: " _ ..Body(tT.LastRequest))
    Do $$$AssertEquals(tResult, "GREEN", "the canned reply is parsed back into the operation's result")
}

/// A QUALIFIED client (the wizard's default) writes its body in the default namespace -- and
/// registering `urn` declares the prefix without using it.
Method TestQualifiedBodyIgnoresTheRegisteredPrefix()
{
    Set tClient = ..Client("Example.Vendor.WSC.UrnStatusClient", .tT)
    Do tClient.GetStatus("Q0")
    Do $$$AssertTrue(..Body(tT.LastRequest) [ ("<GetStatus xmlns=""" _ ..#SERVICENS _ """>"), "default form: body element in a default namespace, no prefix: " _ ..Body(tT.LastRequest))

    Set tSC = tClient.%AddEnvelopeNamespace(..#SERVICENS, "urn")
    Do $$$AssertStatusOK(tSC, "%AddEnvelopeNamespace accepts the registration")
    Do tClient.GetStatus("Q1")
    Do $$$AssertTrue(..Envelope(tT.LastRequest) [ ("xmlns:urn='" _ ..#SERVICENS _ "'"), "the prefix IS declared on the Envelope: " _ ..Envelope(tT.LastRequest))
    Do $$$AssertTrue(..Body(tT.LastRequest) [ ("<GetStatus xmlns=""" _ ..#SERVICENS _ """>"), "...and the body is unchanged: " _ ..Body(tT.LastRequest))
    Do $$$AssertNotTrue(..Body(tT.LastRequest) [ "<urn:", "no element in the body uses it")
}

/// An UNQUALIFIED client writes its wrapper with a prefix, and takes `urn` when it is registered
/// for the type namespace. Children stay unprefixed -- unqualified means local elements carry none.
Method TestUnqualifiedBodyTakesThePrefix()
{
    Set tClient = ..Client("Example.Vendor.WSC.UrnStatusUnqualified", .tT)
    Do tClient.GetStatus("U0")
    Do $$$AssertTrue(..Body(tT.LastRequest) [ "<types:GetStatus>", "nothing registered: IRIS invents the prefix `types`: " _ ..Body(tT.LastRequest))

    Do tClient.%AddEnvelopeNamespace(..#TYPENS, "urn")
    Do tClient.GetStatus("U1")
    Do $$$AssertTrue(..Body(tT.LastRequest) [ "<urn:GetStatus><code>U1</code></urn:GetStatus>", "registered for the type namespace: `urn:` on the wrapper, children unprefixed: " _ ..Body(tT.LastRequest))
}

/// The body element lives in TYPENAMESPACE. Registering `urn` for NAMESPACE is accepted, declared,
/// and never used.
Method TestPrefixMustBindTheTypeNamespace()
{
    Set tClient = ..Client("Example.Vendor.WSC.UrnStatusUnqualified", .tT)
    Do tClient.%AddEnvelopeNamespace(..#SERVICENS, "urn")
    Do tClient.GetStatus("N1")
    Do $$$AssertTrue(..Envelope(tT.LastRequest) [ ("xmlns:urn='" _ ..#SERVICENS _ "'"), "declared on the Envelope: " _ ..Envelope(tT.LastRequest))
    Do $$$AssertTrue(..Body(tT.LastRequest) [ "<types:GetStatus>", "but the body still uses `types`: " _ ..Body(tT.LastRequest))
}

/// THE SILENT ONE. A registration is consumed by the call it precedes.
Method TestRegistrationLastsOneCall()
{
    Set tClient = ..Client("Example.Vendor.WSC.UrnStatusUnqualified", .tT)
    Do tClient.%AddEnvelopeNamespace(..#TYPENS, "urn")
    Do tClient.GetStatus("R1")
    Do $$$AssertTrue(..Body(tT.LastRequest) [ "<urn:GetStatus>", "first call after registering: `urn:`")
    Do tClient.GetStatus("R2")
    Do $$$AssertTrue(..Body(tT.LastRequest) [ "<types:GetStatus>", "second call, nothing re-registered: back to `types:` -- " _ ..Body(tT.LastRequest))
    Do $$$AssertNotTrue(..Envelope(tT.LastRequest) [ "xmlns:urn=", "and the declaration is gone from the Envelope too")
}

/// The BO from the soap-bo asset, over several messages on ONE adapter client -- which is what a
/// running job does, since the adapter builds %Client once when WebServiceClientClass is applied.
Method TestBoPrefixesEveryMessage()
{
    Set tBO = ##class(Example.Vendor.BO.UrnStatus).%New(..#CONFIGNAME)
    Do $$$AssertTrue($IsObject(tBO), "the BO instantiates with a config name (§6.14)")
    Set tBO.Adapter.WebServiceClientClass = "Example.Vendor.WSC.UrnStatusUnqualified"
    Set tClient = tBO.Adapter.%Client
    Set tT = ##class(Example.Vendor.UTL.SoapCaptureTransport).%New()
    Set tClient.Transport = tT
    // What a job does once its settings are applied. Called so that a BO which registers the prefix
    // in OnInit -- once -- is tested the way it would run, and fails on message 2, not on message 1.
    Do $$$AssertStatusOK(tBO.OnInit(), "OnInit, as at job start")

    For tI = 1:1:3 {
        Set tReq = ##class(Ens.StringRequest).%New()
        Set tReq.StringValue = "M" _ tI
        Set tSC = tBO.GetStatus(tReq, .tRsp)
        Do $$$AssertStatusOK(tSC, "message " _ tI _ " is sent")
        Do $$$AssertTrue(..Body(tT.LastRequest) [ ("<urn:GetStatus><code>M" _ tI _ "</code>"), "message " _ tI _ " carries `urn:`: " _ ..Body(tT.LastRequest))
        Do $$$AssertEquals($Select($IsObject($Get(tRsp)): tRsp.StringValue, 1: "<no response>"), "OK", "message " _ tI _ " maps the reply")
    }
    Do $$$AssertEquals(tT.Calls, 3, "three messages, three requests, one client")
    Do $$$AssertTrue(tBO.Adapter.%Client = tClient, "the adapter kept the SAME client throughout -- why per-message matters")
}

/// The asset's header claims the BO need not know which kind of client it was given: on a QUALIFIED
/// client the registration is harmless. Harmless means the message is still sent and the reply still
/// mapped -- and the body is the default form, because a qualified client never uses the prefix.
Method TestBoIsHarmlessOnAQualifiedClient()
{
    Set tBO = ##class(Example.Vendor.BO.UrnStatus).%New(..#CONFIGNAME)
    Set tBO.Adapter.WebServiceClientClass = "Example.Vendor.WSC.UrnStatusClient"
    Set tT = ##class(Example.Vendor.UTL.SoapCaptureTransport).%New()
    Set tBO.Adapter.%Client.Transport = tT
    Set tReq = ##class(Ens.StringRequest).%New()
    Set tReq.StringValue = "Q9"
    Set tSC = tBO.GetStatus(tReq, .tRsp)
    Do $$$AssertStatusOK(tSC, "the message is sent: " _ $System.Status.GetErrorText(tSC))
    Do $$$AssertEquals($Select($IsObject($Get(tRsp)): tRsp.StringValue, 1: "<no response>"), "OK", "and the reply is mapped")
    Do $$$AssertTrue(..Body(tT.LastRequest) [ ("<GetStatus xmlns=""" _ ..#SERVICENS _ """><code>Q9</code>"), "body in the default form, unprefixed: " _ ..Body(tT.LastRequest))
}

/// The guard: an item with no WebServiceClientClass is a named error, not an <INVALID OREF>.
Method TestBoUnsetClientIsANamedError()
{
    Set tBO = ##class(Example.Vendor.BO.UrnStatus).%New(..#CONFIGNAME)
    Set tReq = ##class(Ens.StringRequest).%New()
    Set tReq.StringValue = "X"
    Set tSC = tBO.GetStatus(tReq, .tRsp)
    Do $$$AssertStatusNotOK(tSC, "with no client class configured the call must fail")
    Do $$$AssertTrue($System.Status.GetErrorText(tSC) [ "WebServiceClientClass", "and the error names the setting: " _ $System.Status.GetErrorText(tSC))
}

/// The remedy for a qualified client: write the body. Every element prefixed, arguments escaped.
Method TestBodyWriterPrefixesEveryElement()
{
    Set tClient = ..Client("Example.Vendor.WSC.UrnStatusUrnBody", .tT)
    Set tResult = tClient.GetStatus("X&1")
    Do $$$AssertTrue(..Body(tT.LastRequest) [ ("<urn:GetStatus xmlns:urn=""" _ ..#SERVICENS _ """><urn:code>X&amp;1</urn:code></urn:GetStatus>"), "every element prefixed, & escaped: " _ ..Body(tT.LastRequest))
    Do $$$AssertEquals(tResult, "OK", "the reply still parses -- only the request body was hand-written")
    Do $$$AssertEquals(tClient.WriteSOAPBodyMethod, "", "the operation cleared the hook behind itself")
}

/// The %SOAP.WebBase doc comment declares the override with no return type; WriteSOAPMessage calls
/// it as `Set sc = $method(...)`, so a method written as documented raises <COMMAND> on every call.
Method TestBodyWriterReturnsAStatus()
{
    Set tM = ##class(%Dictionary.CompiledMethod).%OpenId("Example.Vendor.WSC.UrnStatusUrnBody||WriteUrnBody")
    Do $$$AssertTrue($IsObject(tM), "the writer method exists")
    Do $$$AssertEquals($Select($IsObject(tM): tM.ReturnType, 1: "<missing>"), "%Library.Status", "it returns a %Status, whatever the doc comment shows")
}

/// Why the operation clears the hook: the client itself does not. Set from outside, it survives
/// the call -- so it would fire on the NEXT operation too, writing a GetStatus body for it.
Method TestBodyWriterHookIsNotReset()
{
    Set tClient = ..Client("Example.Vendor.WSC.UrnStatusUrnBody", .tT)
    Set tClient.WriteSOAPBodyMethod = "WriteUrnBody"
    Do tClient.WebMethod("GetStatus").Invoke(tClient, "urn:example:vendor:status/GetStatus", "H1")
    Do $$$AssertTrue(..Body(tT.LastRequest) [ "<urn:code>H1</urn:code>", "the hook wrote the body")
    Do $$$AssertEquals(tClient.WriteSOAPBodyMethod, "WriteUrnBody", "and is still set after the call")
}

}
