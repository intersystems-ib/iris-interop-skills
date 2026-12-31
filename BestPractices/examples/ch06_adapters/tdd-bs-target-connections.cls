/// Rule: BestPractices_Interop_IRIS.md §6.22 "A custom host's target setting: type it `Ens.DataType.ConfigName`, and send to one name"
/// Validity: Verified against IRIS for Health Community 2026.1 — and RUN.
/// Severity: Medium (nothing fails; the production diagram shows a service connected to nothing).
///
/// Pattern: the oracle for the target setting of the three custom Business Services in
/// `skills/business-services/assets/`. The Portal draws the lines of Production Configuration from
/// each host's `OnGetConnections()`, so that is what this calls.
///
/// NO PRODUCTION IS NEEDED. An unsaved `Ens.Config.Item` carrying the setting is enough: the
/// callback reads the item it is given and never looks the item up.
///
/// TestStringTargetIsInvisible IS THE CONTROL. `GetPropertyConnections()` is the generated half of
/// the default callback, and on a prebuilt service whose `TargetConfigNames` is a `%String` it
/// returns no target. The same class's `OnGetConnections()` does, because EnsLib overrides it by
/// hand. A custom service typed `%String` gets the first half only.
///
/// RED FIRST, measured: with the three services typed `%String` the three service tests FAIL and the
/// control passes; typed `Ens.DataType.ConfigName`, 4 of 4 pass.
///
/// HOW TO RUN IT -- one compiled class per call, `pattern` does not expand a package:
///     iris_test(pattern="Example.Tests.BsTargetConnections", namespace="<NS>")
Class Example.Tests.BsTargetConnections Extends %UnitTest.TestCase
{

/// An unsaved config item for `pClass` whose target setting is `pTarget`.
ClassMethod ItemFor(pClass As %String, pTarget As %String) As Ens.Config.Item
{
    Set tItem = ##class(Ens.Config.Item).%New()
    Set tItem.Name = "BS.UnderTest"
    Set tItem.ClassName = pClass
    Set tSetting = ##class(Ens.Config.Setting).%New()
    Set tSetting.Target = "Host"
    Set tSetting.Name = "TargetConfigNames"
    Set tSetting.Value = pTarget
    Do tItem.Settings.Insert(tSetting)
    Quit tItem
}

/// The assertion the three service tests share.
Method AssertConnects(pClass As %String)
{
    Do $classmethod(pClass, "OnGetConnections", .tFound, ..ItemFor(pClass, "Router.X"))
    Do $$$AssertTrue($Data(tFound("Router.X")), pClass _ " draws a connection to Router.X")
    Do $$$AssertNotTrue($Data(tFound("Router.Y")), pClass _ " draws no connection to a name it was not given")
}

Method TestStringTargetIsInvisible()
{
    Set tClass = "EnsLib.File.PassthroughService"
    Set tType = ##class(%Dictionary.CompiledProperty).%OpenId(tClass _ "||TargetConfigNames").Type
    Do $$$AssertEquals(tType, "%Library.String", "precondition: the prebuilt target setting is a %String")

    Set tItem = ..ItemFor(tClass, "Router.X")
    Do $classmethod(tClass, "GetPropertyConnections", .tGenerated, tItem)
    Do $$$AssertNotTrue($Data(tGenerated("Router.X")), "the generated half ignores a %String target")
    Do $classmethod(tClass, "OnGetConnections", .tOverridden, tItem)
    Do $$$AssertTrue($Data(tOverridden("Router.X")), "EnsLib's own override is what draws it")
}

Method TestFileServiceConnects()
{
    Do ..AssertConnects("Example.BS.CensusFileReader")
}

Method TestRestServiceConnects()
{
    Do ..AssertConnects("Example.BS.PreauthRest")
}

Method TestScheduledServiceConnects()
{
    Do ..AssertConnects("Demo.BS.NightlyExtract")
}

}
