/// Rule: BestPractices_Interop_IRIS.md §6.21 "Driving `EnsLib.SQL.OutboundAdapter` headless: give it a `BusinessHost`, then `OnInit()`"
/// Validity: Verified against IRIS for Health Community 2026.2 (Build 221U) — compiled, and RUN against a
/// working and a broken DSN on BOTH stacks (#450). The 2026.1 version of this file was wrong; see below.
/// Severity: High (without a host, a WORKING connection is reported as a failed one).
///
/// Pattern: probe a SQL outbound connection from outside a production — from a `[SqlProc]`, a terminal,
/// an MCP call — so a DSN, a credential set and a driver can be checked before any interop item exists.
///
/// THE CALL ORDER IS: settings -> `BusinessHost` -> `OnInit()` -> `Connect()` / work -> `Kill rs` ->
/// `Do ..Disconnect()`.
///
/// THE ADAPTER NEEDS A HOST OBJECT, AND NOTHING SAYS SO. Inside a production the Business Operation sets
/// `..BusinessHost` on its adapter. Built by hand it is empty, and the adapter dereferences it in three
/// places -- each crash names a different frame and none names the missing host:
///
///     OnInit()                 RAISES <INVALID OREF> initAdapterJG+2^EnsLib.JavaGateway.Common.1
///                              (..BusinessHost.%GetParameter("LOGCONNECTIONS"))
///     Connect() that SUCCEEDS  returns <Ens>ErrOutConnectException / ErrOutConnectFailed wrapping
///                              <SUBSCRIPT> ConnectedSet+3^EnsLib.SQL.Common.1 -- the connection opened,
///                              then the job-monitor update keyed on ..BusinessHost.%ConfigName crashed
///     ExecuteQuery afterwards  <INVALID OREF> Prepare+1^EnsLib.SQL.CommonJ.1
///
/// The second row is the dangerous one: on a DSN that works, the probe answers "connect failed". Measured
/// on 2026.2 with a working ODBC DSN and a working JDBC DSN (IRIS as its own target), one fresh process
/// per cell; this class as written answers "OK" for both and a named cause for an absent DSN, a missing
/// JDBCDriver and an unknown credential set:
///
///                           no host                              host set
///     ODBC  OnInit()        raises initAdapterJG+2               rows=3
///     ODBC  Connect()       "connect failed" (ConnectedSet+3)    rows=3
///     JDBC  OnInit()        raises initAdapterJG+2               rows=3
///     JDBC  Connect() only  "connect failed" (OnConnectProxy+2)  the SAME -- JDBC needs OnInit, host or not
///
/// Any object that answers %GetParameter and %ConfigName will do. `%New()` on a host class with NO
/// argument returns "" -- give it a config name: `##class(Ens.BusinessProcess).%New("SqlProbe")`, or
/// your own BO class with its item name, `##class(Pkg.BO.X).%New("BO.X")`. Both measured; the item does
/// not have to exist.
///
/// THE 2026.1 VERSION SAID "CALL Connect(), NEVER OnInit()". That was measured only on connections that
/// FAILED, where Connect never reaches ConnectedSet, and it is wrong both ways: for JDBC, OnInit is what
/// creates the Java gateway object, so Connect without it fails at OnConnectProxy+2 even with a host.
///
/// JGService FOR A jdbc: DSN. Headless, it may name the External Language Server itself (`%JDBC Server`):
/// `initJG` checks `$system.external.serverExists(JGService)` first and then needs NO production -- measured,
/// rows=3 with no production running. Naming a production ITEM (`Util.JDBCGateway`) instead needs that
/// production RUNNING; stopped, OnInit returns "No Config Item found for 'Util.JDBCGateway'". A production
/// item still names the item (ESQL §3.1, see business-operations references/jdbc-sql.md).
///
/// THE DSN TEXT ALONE PICKS THE STACK, measured: a `jdbc:` prefix goes to JDBC and then needs `JDBCDriver`
/// ("Unable to connect with empty JDBCDriver setting value"); anything else is an ODBC DSN name that must
/// be registered with the driver manager ("SQLState (IM002) Data source name not found").
/// `DSN = "FHIRTEST"` does NOT mean "the local namespace".
///
/// `Disconnect` IS VOID: `Do ..Disconnect()` is safe even unconnected; `Set tSC = ..Disconnect()` RAISES
/// <COMMAND>. And DO NOT READ A RESULT SET AFTER Disconnect: `rs.Next()` then raises
/// <INVALID OREF> Fetch+2^EnsLib.SQL.CommonJ.1. Kill the result set first, then disconnect.
Class Example.UTL.SqlProbe Extends %RegisteredObject
{

/// Seconds to wait for the connection. Short on purpose: a probe should fail fast.
Parameter TIMEOUT As INTEGER = 5;

/// Probe a DSN and report in one line. Callable from SQL, so a connection can be checked with no
/// production, no Business Operation and no Terminal:
///     SELECT Example_UTL.SqlProbe_Check('MyDsn', 'MyCredentialSet')
///     SELECT Example_UTL.SqlProbe_Check('jdbc:postgresql://db:5432/app', 'AppCreds',
///                                        'org.postgresql.Driver', '/jdbc/postgresql.jar')
/// Returns a human-readable verdict rather than a %Status, because the caller here is a person or a
/// tool reading one cell, not code branching on it.
ClassMethod Check(pDsn As %String, pCredentials As %String = "", pJDBCDriver As %String = "", pJDBCClasspath As %String = "", pJGService As %String = "%JDBC Server") As %String [ SqlProc ]
{
    #Dim tAdapter As EnsLib.SQL.OutboundAdapter
    Try {
        Set tAdapter = ##class(EnsLib.SQL.OutboundAdapter).%New()
        If '$IsObject(tAdapter) {
            Return "FAILED: %New() returned no object"
        }
        Set tAdapter.DSN = pDsn
        If pCredentials '= "" { Set tAdapter.Credentials = pCredentials }
        If ..Route(pDsn) = "JDBC" {
            Set tAdapter.JDBCDriver = pJDBCDriver
            Set tAdapter.JDBCClasspath = pJDBCClasspath
            Set tAdapter.JGService = pJGService
        }
        // The host a production would have set. Without it a WORKING connection reports as failed.
        Set tAdapter.BusinessHost = ##class(Ens.BusinessProcess).%New("SqlProbe")
        Set tSC = tAdapter.OnInit()
        If $$$ISERR(tSC) {
            Do tAdapter.Disconnect()
            Return "NO: " _ ..Route(pDsn) _ " init failed -- " _ $System.Status.GetErrorText(tSC)
        }
        Set tSC = tAdapter.Connect(..#TIMEOUT)
        If $$$ISERR(tSC) {
            // `Do`, not `Set`: Disconnect is VOID and assigning it raises <COMMAND>.
            Do tAdapter.Disconnect()
            Return "NO: " _ ..Route(pDsn) _ " connect failed -- " _ $System.Status.GetErrorText(tSC)
        }
        Set tVerdict = "OK: " _ ..Route(pDsn) _ " connected to '" _ pDsn _ "'"
        Do tAdapter.Disconnect()
        Return tVerdict
    }
    Catch tException {
        // A raise, not a status, is the signature of calling the adapter outside the shape it expects.
        Return "RAISED <" _ tException.Name _ "> at " _ tException.Location _ " -- an exception, not a %Status"
    }
}

/// Which driver stack this DSN will use. Measured: the DSN text alone decides it.
ClassMethod Route(pDsn As %String) As %String
{
    Quit $Select($ZConvert($Extract(pDsn, 1, 5), "L") = "jdbc:":"JDBC", 1:"ODBC")
}

}
