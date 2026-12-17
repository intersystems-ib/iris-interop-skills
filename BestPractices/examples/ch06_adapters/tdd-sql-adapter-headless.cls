/// Rule: BestPractices_Interop_IRIS.md §6.21 "Driving `EnsLib.SQL.OutboundAdapter` headless: give it a `BusinessHost`, then `OnInit()`"
/// Validity: Verified against IRIS for Health Community 2026.2 (Build 221U) — and RUN (#450).
/// Severity: High (without a host, a working connection is reported as a failed one).
///
/// Pattern: the oracle for `sql-adapter-headless-probe.cls`.
///
/// TWO KINDS OF TEST, deliberately separated:
///   - every test but one runs with NO DSN registered and no production up, and pins the SHAPE of a
///     failure -- raise versus status, which frame, which stack -- because that is what a developer meets
///     before anything is configured, and it is all the gate instance can offer;
///   - TestAWorkingConnectionNeedsAHost needs a connection that WORKS, because the defect #450 found only
///     exists on success: without a host, Connect() opens the connection and then crashes in
///     ConnectedSet, so it reports "connect failed" about a good DSN. The 2026.1 version of this suite
///     asserted no successful connection "deliberately", and that is exactly how it certified a probe
///     that answered NO for every working DSN. Configure one or more DSNs before running it:
///         Set ^Example.SqlProbe(1) = $ListBuild("MyOdbcDsn", "MyCreds")
///         Set ^Example.SqlProbe(2) = $ListBuild("jdbc:...", "MyCreds", "<JDBCDriver>", "<JDBCClasspath>")
///     With none configured it logs that it was not exercised and asserts nothing -- read a green run
///     on an unconfigured instance as "the failure shapes hold", never as "the probe connects".
///
/// RUN AND MUTATION-CHECKED on 2026.2, with one ODBC and one JDBC working DSN configured (IRIS as its own
/// target), each mutation applied to the PROBE, one at a time:
///
///     as shipped                                     7 methods, 0 failed
///     BusinessHost line removed from Check()         2 failed -- TestAWorkingConnectionNeedsAHost,
///                                                                TestTheProbeReportsRatherThanRaising
///     OnInit() call removed from Check()             1 failed -- TestAWorkingConnectionNeedsAHost (JDBC row)
///     Disconnect assigned instead of Do'd            1 failed -- TestTheProbeReportsRatherThanRaising
///     Route always says ODBC                         2 failed -- TestAWorkingConnectionNeedsAHost,
///                                                                TestTheDsnTextAloneChoosesOdbcOrJdbc
///     reverted                                       7 methods, 0 failed
///
/// Unconfigured (no ^Example.SqlProbe), as shipped: 7 methods, 0 failed, and the NOT EXERCISED line logged.
///
/// HOW TO RUN IT -- one compiled class per call, `pattern` does not expand a package:
///     iris_test(pattern="Example.Tests.SqlAdapterHeadless", namespace="<NS>")
Class Example.Tests.SqlAdapterHeadless Extends %UnitTest.TestCase
{

/// An ODBC DSN name that must not exist. If someone registers this, the suite tells you by failing.
Parameter ABSENTDSN As STRING = "example-dsn-that-does-not-exist";

Parameter JDBCDSN As STRING = "jdbc:example://host/db";

/// `OnInit()` RAISES when the adapter has no `BusinessHost` -- it does not return an error status, so
/// error handling built on `$$$ISERR` never sees it. The differential is the host, ONE property: with a
/// host the same call returns $$$OK. (The 2026.1 suite blamed an empty JGService; it never set a host.)
Method TestOnInitRaisesWithoutABusinessHost() As %Status
{
    Set tAdapter = ##class(EnsLib.SQL.OutboundAdapter).%New()
    Do $$$AssertTrue($IsObject(tAdapter), "POSITIVE CONTROL: the adapter was constructed, so the raise below is from OnInit and not from %New")
    Set tAdapter.DSN = ..#ABSENTDSN
    Set tRaised = "", tLocation = ""
    Try {
        Set tSC = tAdapter.OnInit()
        Set tRaised = "<none -- returned a status: " _ $System.Status.GetErrorText(tSC) _ ">"
    }
    Catch tException {
        Set tRaised = tException.Name
        Set tLocation = tException.Location
    }
    Do $$$AssertEquals(tRaised, "<INVALID OREF>", "OnInit() with no BusinessHost RAISES, got: " _ tRaised)
    // And the location names none of the things the developer wrote.
    Do $$$AssertTrue(tLocation [ "initAdapterJG", "at initAdapterJG, which dereferences ..BusinessHost: " _ tLocation)
    Do $$$AssertNotTrue(tLocation [ "SQL.OutboundAdapter", "it does NOT name the adapter class")
    // The differential: the same adapter settings plus a host.
    Set tHosted = ##class(EnsLib.SQL.OutboundAdapter).%New()
    Set tHosted.DSN = ..#ABSENTDSN
    Set tHosted.BusinessHost = ##class(Ens.BusinessProcess).%New("SqlProbe")
    Do $$$AssertTrue($IsObject(tHosted.BusinessHost), "POSITIVE CONTROL: %New WITH a config name returns a host object")
    Do $$$AssertNotTrue($IsObject(##class(Ens.BusinessProcess).%New()), "while %New() with NO argument returns ''")
    Set tRaised = "", tText = ""
    Try {
        Set tSC = tHosted.OnInit()
        Set tText = $Select($$$ISOK(tSC):"OK", 1:$System.Status.GetErrorText(tSC))
    }
    Catch tException {
        Set tRaised = tException.Name _ " at " _ tException.Location
    }
    Do $$$AssertEquals(tRaised, "", "with a host, OnInit() does not raise; got: " _ tRaised)
    // OK even though the DSN is absent: StayConnected=-1 makes OnInit try to connect and only LOG a
    // warning when it cannot. So OnInit's status says nothing about the DSN -- check Connect()'s.
    Do $$$AssertEquals(tText, "OK", "and returns $$$OK even on an absent DSN, so it proves nothing about the DSN: " _ tText)
    Do tHosted.Disconnect()
    Quit $$$OK
}

/// A JGService naming a production item that does not resolve returns a STATUS -- because `initJG`
/// fails before `initAdapterJG` ever reaches the host. An earlier failure masking the later one, not a
/// cure: fix the item name and the raise above comes back unless a host is set.
Method TestANonEmptyJGServiceReturnsAStatusInstead() As %Status
{
    Set tAdapter = ##class(EnsLib.SQL.OutboundAdapter).%New()
    Set tAdapter.DSN = ..#ABSENTDSN
    Set tAdapter.JGService = "ExampleGatewayItemThatIsNotConfigured"
    Set tRaised = "", tText = ""
    Try {
        Set tSC = tAdapter.OnInit()
        Set tText = $System.Status.GetErrorText(tSC)
    }
    Catch tException {
        Set tRaised = tException.Name
    }
    Do $$$AssertEquals(tRaised, "", "with an unresolvable JGService item, OnInit() returns rather than raising; got a raise: " _ tRaised)
    // POSITIVE CONTROL: it must still be an ERROR status -- if it succeeded, this test would be
    // asserting nothing about the JGService path at all.
    Do $$$AssertNotEquals(tText, "", "POSITIVE CONTROL: it is still an error status, so the JGService path really was taken")
    Do $$$AssertTrue(tText [ "No Config Item found", "and the status names the missing config item: " _ tText)
    Quit $$$OK
}

/// On a DSN that FAILS, `Connect()` reports through a status and names the DSN -- with or without a host,
/// because it never reaches ConnectedSet. What it does on a DSN that works is TestAWorkingConnectionNeedsAHost.
Method TestConnectReturnsAStatusAndNamesTheDsn() As %Status
{
    Set tAdapter = ##class(EnsLib.SQL.OutboundAdapter).%New()
    Set tAdapter.DSN = ..#ABSENTDSN
    Set tRaised = "", tText = ""
    Try {
        Set tSC = tAdapter.Connect(5)
        Set tText = $System.Status.GetErrorText(tSC)
    }
    Catch tException {
        Set tRaised = tException.Name _ " at " _ tException.Location
    }
    Do $$$AssertEquals(tRaised, "", "Connect() reports through a %Status and does not raise; got: " _ tRaised)
    Do $$$AssertNotEquals(tText, "", "POSITIVE CONTROL: an unregistered DSN really does fail, so the text below is a real failure")
    Do $$$AssertTrue(tText [ ..#ABSENTDSN, "and the error names the DSN that failed, which OnInit's never does: " _ tText)
    Do $$$AssertTrue(tText [ "ErrOutConnectFailed", "as <Ens>ErrOutConnectFailed")
    Quit $$$OK
}

/// The DSN text alone picks the driver stack.
Method TestTheDsnTextAloneChoosesOdbcOrJdbc() As %Status
{
    Set tOdbc = ..ConnectText(..#ABSENTDSN)
    Set tJdbc = ..ConnectText(..#JDBCDSN)
    // POSITIVE CONTROL: both attempts produced text, so comparing them is meaningful.
    Do $$$AssertNotEquals(tOdbc, "", "POSITIVE CONTROL: the plain DSN produced an error to inspect")
    Do $$$AssertNotEquals(tJdbc, "", "POSITIVE CONTROL: the jdbc: DSN produced an error to inspect")
    Do $$$AssertTrue(tOdbc [ "ODBC Connect failed", "a plain DSN name routes to ODBC: " _ tOdbc)
    Do $$$AssertTrue(tJdbc [ "JDBC Connect failed", "a jdbc: prefix routes to JDBC: " _ tJdbc)
    // The sample's own classifier must agree with what the adapter actually did.
    Do $$$AssertEquals(##class(Example.UTL.SqlProbe).Route(..#ABSENTDSN), "ODBC", "and the probe classifies the plain DSN the same way")
    Do $$$AssertEquals(##class(Example.UTL.SqlProbe).Route(..#JDBCDSN), "JDBC", "and the jdbc: DSN the same way")
    Quit $$$OK
}

/// `Disconnect` is VOID. `Do` is safe even when no connection was ever made; `Set` raises <COMMAND>.
Method TestDisconnectIsVoidAndSafeToCallUnconnected() As %Status
{
    Set tDef = ##class(%Dictionary.CompiledMethod).%OpenId("EnsLib.SQL.OutboundAdapter||Disconnect", 0)
    Do $$$AssertTrue($IsObject(tDef), "POSITIVE CONTROL: Disconnect is in the dictionary")
    Do $$$AssertEquals(tDef.ReturnType, "", "Disconnect declares NO return type, so `Set tSC = ..Disconnect()` raises <COMMAND>")
    // Contrast with a sibling on the same class, or "no return type" could just mean the query is broken.
    Set tConnect = ##class(%Dictionary.CompiledMethod).%OpenId("EnsLib.SQL.OutboundAdapter||Connect", 0)
    Do $$$AssertEquals(tConnect.ReturnType, "%Library.Status", "POSITIVE CONTROL: Connect on the same class DOES return a status -- which is why the mistake is natural")
    // And behaviourally: Do on a never-connected adapter is safe.
    Set tAdapter = ##class(EnsLib.SQL.OutboundAdapter).%New()
    Set tRaised = ""
    Try {
        Do tAdapter.Disconnect()
    }
    Catch tException {
        Set tRaised = tException.Name
    }
    Do $$$AssertEquals(tRaised, "", "Do ..Disconnect() on a never-connected adapter returns normally; got: " _ tRaised)
    Do $$$AssertEquals(tAdapter.Connected, 0, "and leaves Connected = 0")
    Quit $$$OK
}

/// The probe itself: a bad DSN comes back as a diagnosable line, never as a raise escaping to the caller.
Method TestTheProbeReportsRatherThanRaising() As %Status
{
    Set tRaised = "", tVerdict = ""
    Try {
        Set tVerdict = ##class(Example.UTL.SqlProbe).Check(..#ABSENTDSN)
    }
    Catch tException {
        Set tRaised = tException.Name
    }
    Do $$$AssertEquals(tRaised, "", "Check() swallows nothing but escapes nothing either; got a raise: " _ tRaised)
    Do $$$AssertTrue(tVerdict [ "NO: ODBC", "it reports the route and the failure: " _ tVerdict)
    Do $$$AssertTrue(tVerdict [ ..#ABSENTDSN, "and names the DSN in the message")
    Quit $$$OK
}

/// THE TEST #450 NEEDED. Without a host, Connect() OPENS the connection and then crashes in ConnectedSet
/// (the job-monitor key is ..BusinessHost.%ConfigName), so a working DSN is reported as failed. The probe
/// sets a host and calls OnInit, and must answer OK. Needs working DSNs in ^Example.SqlProbe -- see the
/// class header; with none it asserts nothing and says so.
Method TestAWorkingConnectionNeedsAHost() As %Status
{
    Set tKey = $Order(^Example.SqlProbe(""))
    If tKey = "" {
        Do $$$LogMessage("NOT EXERCISED: no working DSN in ^Example.SqlProbe -- this green says nothing about a successful connection")
        Quit $$$OK
    }
    While tKey '= "" {
        Set tRow = ^Example.SqlProbe(tKey)
        Set tDsn = $ListGet(tRow, 1), tCreds = $ListGet(tRow, 2), tDriver = $ListGet(tRow, 3), tPath = $ListGet(tRow, 4)
        // The bare adapter, no host: the connection opens, then ConnectedSet crashes.
        Set tBare = ##class(EnsLib.SQL.OutboundAdapter).%New()
        Set tBare.DSN = tDsn, tBare.Credentials = tCreds
        If $ZConvert($Extract(tDsn, 1, 5), "L") = "jdbc:" {
            Set tBare.JDBCDriver = tDriver, tBare.JDBCClasspath = tPath, tBare.JGService = "%JDBC Server"
            Try { Do tBare.OnInit() } Catch { }    // creates the gateway object, then raises at +2
        }
        Set tText = ""
        Try {
            Set tSC = tBare.Connect(5)
            Set tText = $Select($$$ISOK(tSC):"OK", 1:$System.Status.GetErrorText(tSC))
        }
        Catch tException {
            Set tText = "RAISED " _ tException.Name _ " at " _ tException.Location
        }
        Do $$$AssertTrue(tText [ "ConnectedSet", "[" _ tDsn _ "] without a host, a WORKING DSN is reported as failed, at ConnectedSet: " _ tText)
        Try { Do tBare.Disconnect() } Catch { }
        // The probe: host + OnInit + Connect.
        Set tVerdict = ##class(Example.UTL.SqlProbe).Check(tDsn, tCreds, tDriver, tPath)
        Do $$$AssertTrue($Extract(tVerdict, 1, 3) = "OK:", "[" _ tDsn _ "] the probe connects: " _ tVerdict)
        Set tKey = $Order(^Example.SqlProbe(tKey))
    }
    Quit $$$OK
}

/// Connect once and return the error text, or "" if it somehow succeeded.
ClassMethod ConnectText(pDsn As %String) As %String [ Private ]
{
    Set tAdapter = ##class(EnsLib.SQL.OutboundAdapter).%New()
    Set tAdapter.DSN = pDsn
    Try {
        Set tSC = tAdapter.Connect(5)
        Set tText = $System.Status.GetErrorText(tSC)
    }
    Catch tException {
        Set tText = "RAISED <" _ tException.Name _ ">"
    }
    Do tAdapter.Disconnect()
    Quit tText
}

}
