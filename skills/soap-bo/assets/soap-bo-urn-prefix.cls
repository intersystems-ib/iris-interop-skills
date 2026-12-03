/// Rule: BestPractices_Interop_IRIS.md §6.1.3 "XML namespace alias must literally be `urn`"
/// Validity: Verified against IRIS for Health 2026.2 — and RUN (Example.Tests.SoapUrnPrefix).
/// Severity: Low (vendor-specific) — but the failure is silent after the first message.
///
/// Pattern: a SOAP BO whose vendor rejects any body element that is not literally `urn:`-prefixed.
/// Copy it, set `WebServiceClientClass` on the item to the generated client, and keep
/// `DeclareUrnPrefix()` immediately before EVERY `InvokeMethod`.
///
/// THE CALL: `..Adapter.%Client.%AddEnvelopeNamespace(<type namespace>, "urn")` — a documented
/// `%SOAP.WebBase` method that registers a preferred prefix for a namespace on the NEXT request. The
/// old advice, "instantiate the SOAP client manually so the prefix can be set", named no mechanism;
/// the adapter already holds an instance, and this method is what you call on it.
///
/// WHY EVERY CALL, measured on 2026.2. `%SOAP.WebClient.InvokeClient` ends with
/// `Set ..NamespacesOut = ""` — the registration is consumed by the call it precedes. And the
/// adapter builds `%Client` ONCE, in `WebServiceClientClassSet`, when the setting is applied at job
/// start; `InvokeMethod` reuses it for every message. So a registration made in `OnInit` prefixes
/// the first message the job sends, and every later one goes out with the vendor's `types:` or
/// default-namespace form, with nothing in the BO's code or log to say so.
///
/// WHICH NAMESPACE. The body element is written in the client's `TYPENAMESPACE`, falling back to
/// `NAMESPACE` when that is empty. Registering `urn` for `NAMESPACE` on a client whose type namespace
/// differs is accepted, declared on the Envelope, and never used. `DeclareUrnPrefix()` derives it from
/// the client so the two cannot drift.
///
/// WHEN THIS IS NOT ENOUGH. The prefix is USED only when the generated client is element-unqualified
/// (`Parameter ELEMENTQUALIFIED = 0`, which the wizard writes for `elementFormDefault="unqualified"`).
/// A qualified client — the wizard's default — writes its body in the DEFAULT namespace whatever is
/// registered: `xmlns:urn` appears on the Envelope and the body still reads `<Op xmlns="…">`. That
/// case needs the client to write its own body; `assets/soap-urn-prefix-body-writer.cls` shows
/// the hook and the wrong documented signature that breaks it. Calling this method on a qualified
/// client is harmless, which is why the BO does not have to know which kind it was given.
Class Example.Vendor.BO.UrnStatus Extends Ens.BusinessOperation
{

/// THE line. Never `Extends EnsLib.SOAP.OutboundAdapter`.
Parameter ADAPTER = "EnsLib.SOAP.OutboundAdapter";

Parameter INVOCATION = "Queue";

/// Re-declared with the concrete type so `..Adapter.` reads as the SOAP adapter's API.
/// Documentation, not a compile-time check (§6.12).
Property Adapter As EnsLib.SOAP.OutboundAdapter;

XData MessageMap
{
<MapItems>
  <MapItem MessageType="Ens.StringRequest">
    <Method>GetStatus</Method>
  </MapItem>
</MapItems>
}

/// One vendor operation. The prefix is registered here, per message — never in OnInit.
Method GetStatus(pRequest As Ens.StringRequest, Output pResponse As Ens.StringResponse) As %Status
{
    If '$IsObject(..Adapter.%Client) {
        Set tMsg = "the adapter holds no %Client -- set WebServiceClientClass on this item to the generated client"
        Return $$$ERROR($$$GeneralError, tMsg)
    }
    Set tSC = ..DeclareUrnPrefix()
    Return:$$$ISERR(tSC) tSC
    Set tSC = ..Adapter.InvokeMethod("GetStatus", .tResult, pRequest.StringValue)
    Return:$$$ISERR(tSC) tSC
    Set pResponse = ##class(Ens.StringResponse).%New()
    Set pResponse.StringValue = tResult
    Return $$$OK
}

/// Register `urn` for the namespace the body element is written in. Lasts ONE call.
Method DeclareUrnPrefix() As %Status
{
    Set tClient = ..Adapter.%Client
    Set tNS = $Parameter(tClient, "TYPENAMESPACE")
    Set:tNS="" tNS = $Parameter(tClient, "NAMESPACE")
    Return tClient.%AddEnvelopeNamespace(tNS, "urn")
}

}
