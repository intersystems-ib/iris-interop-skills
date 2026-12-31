# Best Practices and Gotchas — Ensemble & IRIS for Health Interoperability

> Distilled from ~10 years of customer interop projects (2014–2025) across 60+ healthcare and other customers. Synthesized 2026-05-07 by InterSystems Iberia.

## How to read this document

Each rule is tagged with:
- **Validity** — `Still valid` / `Resolved in IRIS X.Y` / `Superseded by ...` / `Historical` / `Verify against current docs`
- **Severity** — `High` (data-loss / outage risk) / `Medium` (significant operational impact) / `Low` (style / efficiency / informational)

## Provenance

Derived from field engagements; non-technical and customer-specific material was excluded.

> **Scope note (2026-05-13).** This document was originally synthesised as a generalist Ensemble/IRIS best-practices reference. It has been trimmed to focus on **IRIS Interoperability** patterns (BS/BP/BO/DTL/Rules, HL7 v2/v3/CDA, FHIR, SOAP/REST adapters, alerting, security on interop endpoints, migration of interop productions). Material on platform performance/sizing, mirroring/HA/backups, generic IRIS migration/install, and non-interop version notes was removed. Chapter numbering preserves the original §N for stable cross-references; gaps (§8, §10) are intentional.

## Table of contents

1. [Production design](#1-production-design)
2. [HL7 v2](#2-hl7-v2)
3. [HL7 v3 / CDA](#3-hl7-v3--cda)
4. [FHIR](#4-fhir)
5. [BPL & DTL patterns](#5-bpl--dtl-patterns)
6. [Adapters & connectivity](#6-adapters--connectivity)
7. [Error handling, retries & alerting](#7-error-handling-retries--alerting)
9. [Deployment, source control & CI/CD](#9-deployment-source-control--cicd)
11. [Security](#11-security)
12. [Monitoring & operations](#12-monitoring--operations)
13. [Migration of Interop productions](#13-migration-of-interop-productions)
14. [Version-specific notes (interop-relevant)](#14-version-specific-notes-interop-relevant)
15. [Appendix B — References](#appendix-b--references)

---

## 1. Production design

### 1.1 Naming convention (canonical, repeatedly observed)

All ObjectScript classes and Production components follow:

```
<Package>.<TipoComponente>.<NombreComponente>.cls
```

Total length recommended ≤ 45 characters (longer names are silently truncated by some Portal screens).

| Component type | Sub-package | Rule |
|---|---|---|
| Business Service | `.BS` | |
| Business Process | `.BP` | |
| Business Operation | `.BO` | |
| Data Transformation | `.DT` | Name as `<TipoMsgIn>To<TipoMsgOut>` (DataTransform Wizard suggestions key off this pattern) |
| Sub-Transformation | `.DTS` | |
| Message | `.MSG.<Name>{Req|Rsp}` | |
| Business Rule | `.RUL` | |
| Internal data classes (`%Serial`) | `.DAT` | |
| Adapter | `.ADP` | |
| Utility / FunctionSet | `.UTL` | |
| HL7 schema | `.HL7` | |

For **generated SOAP/XSD code** put each generated definition in its own sub-package so it can be deleted and regenerated cleanly:

| Component | Sub-package |
|---|---|
| Generated SOAP client root + proxy | `<Pkg>.<SubPkg>.WSC<Name>` |
| Generated server-side WS class | `<Pkg>.<SubPkg>.WS<Name>` |
| Generated BO | `<Pkg>.<SubPkg>.WSC<Name>.BO` |
| Generated request msg | `<Pkg>.<SubPkg>.WSC<Name>.REQ` |
| Generated response msg | `<Pkg>.<SubPkg>.WSC<Name>.RSP` |

The Production component's `Category` attribute MUST equal the package root (case-insensitive). This drives both the deployment tool and the visual filter in the portal.

- **Why.** Without the discipline, Production gets clobbered on deploy, patched system classes get lost on Ensemble upgrade, and DataTransform-Wizard auto-suggestions break.
- **Validity.** Still valid through IRIS 2024.x.
- **Severity.** High.

### 1.2 Reserved package names (portable convention)

Reserve package names for cross-cutting concerns:

- `Alt` — system classes that had to be patched (re-test on every Ensemble/IRIS upgrade).
- `<Customer>NoExport` — Production class itself + site-config table (must NEVER be deployed across sites).
- `INFRAESTRUCTURA` — system-management classes.
- `SOAPENC` — auto-generated SOAP encoding side classes; do not edit.

- **Validity.** Still valid.
- **Severity.** High.

### 1.3 When to split into multiple namespaces / productions

Drivers for splitting productions:

1. **Ownership / RBAC** — e.g. lab integrations live in their own production owned by the lab vendor.
2. **Tech-stack churn** — FHIR in its own production (DSTU2 → STU3 → R4 evolution; OAuth wizard regeneration).
3. **Security boundary** — external integrations (regional health-record exchanges, e-prescription gateways, etc.) isolated for tighter access control.
4. **Regulatory boundary** — anything subject to differential audit or data-residency rules.

Do **not** split for cosmetic reasons; each split adds operational burden (its own production-monitor, alert circuit, settings, source-control branch).

A later evolution observed at one site (2022+) consolidated to a single `INTEROP` namespace with categories per integration — managed by a deployment tool, with git source control. Both shapes are acceptable; the consolidation makes deployment simpler at the cost of weaker access boundaries.

- **Validity.** Still valid.
- **Severity.** Medium.

### 1.4 Configuration-source precedence — the four levels

Production component settings can come from four levels. Pick the level deliberately:

| Order | Portal colour | Source | Use for |
|---|---|---|---|
| 1 | green | Class property `InitialExpression` | Sensible defaults that almost never change (e.g. `Timeout = 10`) |
| 2 | black | Production XML | Values identical across all environments (these travel with the export) |
| 3 | blue | System Default Settings | Values that **differ** per environment (URLs, hostnames, credentials) |
| (advanced) | — | Registry | Rarely used |

**Visual cue at deploy time:** verify each per-environment setting shows blue in the portal after deploy — black means it is hard-coded in the production XML and will not differ between environments.

- **Why.** Site Defaults are the only settings layer that does NOT migrate via a Production XML deploy. Mis-classify a setting and a deploy clobbers production.
- **Validity.** Still valid.
- **Severity.** High.

### 1.5 Site Configuration: capture all four-environment values BEFORE deploy

When a developer adds a System Default Setting on dev, populate values for ALL environments in the site-configuration mirroring table (convention: `<YourOrg>NoExport.CFG.ConfiguracioSites`) at the same time. Don't wait for the migration day to remember which settings need values per site.

- **Validity.** Still valid.
- **Severity.** Medium.

### 1.6 Production-monitor + alert wiring (canonical baseline checklist)

Every production must include at minimum:

- A production-monitor service. The conventional *item* name is `Ens.ProductionMonitorService`; the `ClassName` you wire it to is `Ens.MonitorService`, which runs every 30 s (default) and “checks all hosts for inactivity”. Both names are real classes doing **different** jobs — `Ens.ProductionMonitorService` is the monitor service for *production status*, calling `UpdateProduction` once it notices the production is not up to date — so a wrong pick fails silently rather than at load.
- An `Ens.Alert` business process configured to handle `Ens.AlertRequest` messages.
- At least one alert-output BO (typically `EnsLib.EMail.AlertOperation` for email; a sink can equally be SMS, file, or a paging system — multiple sinks fan out through the router). Not `Ens.Alarm`: that item services `Ens.AlarmRequest` for BPL `<delay>` and timed waits, and is not an alert sink.

See §7 for the alert circuit details and the "always-on / dedupe" rules.

- **Validity.** Still valid.
- **Severity.** Medium.

### 1.7 ACK reply-code action defaults can swallow application errors

The default HL7 BO `ReplyCodeActions` `:?R=RF,:?E=S,:~=S,:?A=C,:*=S,:I?=W,:T?=C` leaves application-level errors as suspended messages. For HL7 BOs whose calling BP wants to handle the ACK/NACK itself, override to `:?R=C,:?E=C,:~=C,:?A=C,:*=C,:I?=C` so all responses (including NACKs) are completed and the BP gets to inspect them.

- **Why.** Without override, an integration that intentionally returns negative ACKs (rejected admissions, etc.) creates a backlog of suspended messages that look like errors but aren't.
- **Validity.** Still valid.
- **Severity.** Medium.

### 1.8 Failure Timeout default of `-1` means infinite retries

Some HL7 BO classes ship with `Failure Timeout = -1` (retry indefinitely). Always set a finite value.

- **Why.** Pile-up of in-flight retries against an unreachable target consumes queue slots forever.
- **Validity.** Still valid.
- **Severity.** High.

### 1.9 Timeout precedence rule: BO timeouts < BP timeouts

A BO's `Tiempo de espera de respuesta` (Response Timeout) and `Tiempo de espera para error` (Failure Timeout) MUST be smaller than the calling BP's wait timeout. Otherwise the BP fires its timeout first, the BO never gets to mark its own error, and you lose the diagnostic chain.

- **Why.** Whoever times out first owns the error context; if the BP wins, the BO's `Ens.AlertRequest` and stack trace never fire.
- **Validity.** Still valid.
- **Severity.** High.

### 1.10 Scheduled BS concurrency: `PoolSize=1` alone is insufficient

To prevent concurrent execution of a scheduled Business Service: (a) set Pool Size = 1, AND (b) make all calls from the BS synchronous. Async calls let the BS finish before the work does, so a second Scheduler tick can fire while the first is still running. Also: any "manual" entry path (a Studio test or a non-scheduled inbound BS) bypasses the scheduler and is not subject to the lock.

- **Validity.** Still valid.
- **Severity.** Medium.

---

### 1.11 RecordMap file intake — configure the prebuilt service, never subclass it

The only class you author for a delimited-file intake is the **RecordMap definition**. The Business
Service, the poll loop and the per-record dispatch are all prebuilt: configure
`EnsLib.RecordMap.Service.FileService` as a production item with `RecordMap`, `TargetConfigNames`
and `HeaderCount` on target `Host`, and `FilePath`/`Charset` on target `Adapter`.

**Subclassing the FileService to reshape records does not work**, and the reason is worth knowing
before you try it. Verified with `%Dictionary.CompiledMethod` on IRIS for Health 2026.1:
`FileService.OnProcessInput` receives `pInput As %Stream.Object` — **the whole file** — and takes
three arguments. There is no per-record hook on it; `SendRecord()` exists only on the `Batch*`
services. So an override replaces the record loop the service exists to run, and a two-argument
override typed `pInput As EnsLib.RecordMap.Base` does not even compile (`#5478`). Put the reshaping
in a **DTL on the router**, which is where it belongs and where it is testable.

- **Source.** Workshop cohort 2026-09; signatures verified against 2026.1.
- **Validity.** Still valid.
- **Severity.** High — the wrong shape costs a rebuild, and the compile error names the signature, not the design.
- **Example.** `examples/ch01_production/recordmap-censo.cls`, `examples/ch01_production/production-censo-intake.cls`

### 1.12 Production class — the wiring IS the deliverable

A production class is an `Ens.Production` subclass whose entire content is one
`XData ProductionDefinition`. Everything operational lives in that XML: which items exist, their
`ClassName`, their `PoolSize`, and their settings split across target `Host` and target `Adapter`.
Getting the target wrong is the most common cause of "the setting had no effect" — `FilePath` is an
**Adapter** setting, `TargetConfigNames` is a **Host** setting, and the Portal shows them in one
list, which hides the distinction.

`Category` must equal the package root, and item names follow `<Tipo>.<Nombre>`.

- **Source.** Workshop cohort 2026-09.
- **Validity.** Still valid.
- **Severity.** Medium.
- **Example.** `examples/ch01_production/production-censo-intake.cls`

### 1.13 On IRIS for Health, an interop namespace is a FOUNDATION namespace

*Foundation Namespaces* (AFNS), opening line: **"Every interoperability-enabled production needs a
special interoperability-enabled namespace called a foundation namespace."** This is how an interop
namespace is initialised on **IRIS for Health** and **Health Connect** — it is not a FHIR detail and
not a recommendation. A Foundation namespace carries the healthcare interoperability configurations
and the `HS.*` mappings; a plain namespace has none of them.

**On plain IRIS — generic, non-healthcare integration — there is no Foundation concept and no
`HS.*`.** An interop-enabled namespace is all there is. Establish which product you are on first.

**Why it reads as a naming problem.** Without the mapping `HS.FHIRServer.*`, `HS.SDA3.*` and the
rest do not exist, so references look misspelled and people hunt for the "real" class name. And
`Ens.Director` resolves either way, so a namespace can be interop-enabled and still be missing half
the library — "interop-enabled" is not the same question as "Foundation".

| | how |
|---|---|
| **check** | `SELECT Name, Type, Activated FROM HS_Util_Installer.ConfigItem` — the table **existing** is the discriminator. Foundation: a row, `Type='Foundation'`. Plain: `SQLCODE -30, table not found` (AFNS section 1) |
| **create** | `Do ##class(HS.Util.Installer.Foundation).Install("<NS>")` from `HSLIB` (AFNS section 2) |
| **convert** | the **same call**, against the existing namespace — AFNS section 3 is explicit that this is what you must do to use IRIS for Health interoperability in a namespace not created as one |
| **SDA3** | if you use SDA3 transformations, import the SDA3 schema separately (AFNS section 4) |

`Install()` also creates `<NS>PKG.FoundationProduction`, so a production nobody wrote appears in
`iris_production(action=status)` — and a `start` of your own can then refuse with
`<Ens>ErrProductionSuspendedMismatch` naming it. That is a real production with a real class, so it
is the `exists:true` branch of the recovery ladder: stop it by name, do not reach for
`CleanProduction()`.

- **Source.** AFNS sections 1-4; HXFHIRINS section 2.3.1. Verified on IRIS for Health Community
  2026.1, including both controls on the ConfigItem check (Foundation: 1 row; `USER`: `-30`).
- **Validity.** Still valid.
- **Severity.** High — every symptom points at the wrong thing (a class name), and the real cause
  is invisible from the namespace itself.
- **Example.** `examples/ch04_fhir/production-fhir-facade.cls`

### 1.14 Drift between disk and namespace is silent — the check, and the two ways it lies to you

Nothing in the toolchain compares a namespace against its source tree, so the two diverge with no
symptom. Run the check at the end of every build; it is the only thing that notices.

**Its earlier form did not compile**, which is the worst possible defect in a check you are told to
run every time. Reproduced on 2026.1:

```
Continue:$Extract(k, 1, n) '= (pPkg _ ".")   ->  #1012: Expected EOL or spaces : 'n) '='
Continue:$Extract(k,1,n)'=(pPkg_".")         ->  compiles
```

**An ObjectScript postconditional ends at the first space.** The argument must be unbroken, so the
readable spacing you would write anywhere else is a parse error — and nothing in the message points
at spacing. (`Continue` itself is fine with a postconditional inside a loop; outside a loop it is a
different error, `#1051`.)

**Two ways the report lies, and both look like answers.** Measured by running it:

| scenario | output | why |
|---|---|---|
| source tree not mounted where IRIS can see it | `ONLY IN IRIS: <every class>` | `%File` sees the **IRIS host's** filesystem. In a container, `pSrcDir` is a path *inside* the container. |
| package prefix typo'd or over-qualified | **`in sync`** | the namespace side matches zero classes, the disk side finds nothing under it, and an empty comparison returns the same string as a clean one |

The second is the dangerous one: **an empty comparison and a clean comparison are indistinguishable.**
If the report has never named a class you know exists, you have not tested it.

**And the SQL is a string, so the compiler never sees it.** `%ExecDirect` takes the statement as
text — a wrong table, a wrong column, a typo'd `%STARTSWITH` all compile and fail at runtime. Use
`%Dictionary.ClassDefinition`, the documented dictionary class, and never `^oddCOM`/`^oddDEF`, whose
layout is not a contract and which the conformance gate denies reading.

- **Source.** Bank audit 2026-09-18; the helper lived in `production-lifecycle` as bare `ClassMethod`s that no tier could compile.
- **Validity.** Verified against IRIS for Health 2026.1; the `#1012` trap and both failure modes were executed.
- **Severity.** High — a silent lie in the one check that exists to catch silent drift.
- **Example.** `examples/ch01_production/drift-report-disk-vs-namespace.cls`

### 1.15 Pre-flight validation — and why the old validator returned OK for every production it could not read

Check a production **before** starting it: every item's class compiled, and every
`<send transform= target=>` in its routers' rules resolving to a real class and a real item. At
runtime those are `<CLASS DOES NOT EXIST>` or `target 'Y' not an item`, mid-message.

The validator this plugin shipped had three defects, all measured:

**1. It returned `OK` from every path where it could not read anything.** No router found → `OK`.
Rule XData missing → `OK`. Nothing matched in the scan → `OK`. The reassuring answer was also the
answer for *"I checked nothing"*, and the two were indistinguishable. A verdict must therefore have
three values, not two: `OK` (checks ran, nothing wrong), `ISSUES` (checks ran, found problems), and
**`INCONCLUSIVE`** (the check could not be performed). And `OK` should carry its counts — "4 items,
1 router, 1 send target checked" — so an empty check cannot masquerade as a clean one.

**2. It matched the router by the generic class only**, `WHERE ClassName = 'EnsLib.MsgRouter.RoutingEngine'`,
so it never saw an HL7 router (`EnsLib.HL7.MsgRouter.RoutingEngine`). Use
`ClassName LIKE '%MsgRouter.RoutingEngine'`.

**3. `TOP 1` made it pick `Ens.Alert`**, because `Ens.Alert` *is* an `EnsLib.MsgRouter.RoutingEngine`.
Measured against the two gated productions:

| production | what `TOP 1` picked |
|---|---|
| `Example.Alerting.Production` | `Ens.Alert` |
| `Example.Productions.Hl7Intake` | **`Ens.Alert`** — not `Router.Adt`, which exists and is the HL7 class |

So it validated the *alert* rule and reported on that, in a production whose actual routing it had
never looked at. Iterate **every** router match; a production may legitimately have several.

**What the corrected validator found on its first real run**, and it is a defect of exactly the kind
it exists to catch: five of the six gated productions carried an `Ens.Alert` item with
`AlertOnError=0` and **no `BusinessRuleName`**. An `Ens.Alert` router with no rule is **worse than no
`Ens.Alert` item at all** — the framework routes every `Ens.AlertRequest` to it, the rule that would
forward them does not exist, and the alerts are captured and dropped in silence. Those five items
have been removed; the alert circuit is a production of its own (§7.1). `AlertOnError=1` on ordinary
items is what feeds that circuit and needs no local router to be correct.

**On `Ens_Config.Item`:** it *is* a queryable table (see §"is it a table at all" in `interop`), so
embedded `&sql` against it makes the table and its column names compile-verified — a typo fails the
compile instead of waiting for a run. What is not true is that a missing production errors: it
returns **zero rows**, which is precisely why "no items" must never be reported as `OK`.

- **Source.** Bank audit 2026-09-18; the validator lived in `bpl` as a bare `ClassMethod`.
- **Validity.** Verified against IRIS for Health 2026.1; all three defects and the `Ens.Alert` finding were measured.
- **Severity.** High — a gate that says OK when it saw nothing is worse than no gate.
- **Example.** `examples/ch01_production/production-preflight-validator.cls`

### 1.16 System Default Settings accept anything — and auditing them needs the adapter, not just the host

**Nothing validates a System Default Settings row.** Measured on IRIS for Health 2026.1, three rows
saved against a real, registered production:

| row | result |
|---|---|
| `ItemName='BS.Adt'`, `SettingName='FilePath'` (both real) | accepted |
| `ItemName='BS.Typo'` — no such item | **accepted** |
| `SettingName='NoSuchSetting'` — no such setting | **accepted** |

`%Save()` returns `$$$OK` for all three. A misspelled item or setting name produces a row nothing
will ever read, for ever, with no error. This is the archetypal never-read setting, and the only
verification previously on offer was "confirm it shows blue in the portal" — a colour, in a UI.

**The trap that makes a naive audit worse than none.** The obvious check for "is this a real
setting?" is the host class's `GetSettings()`. On `EnsLib.HL7.Service.FileService`:

```
host GetSettings has MessageSchemaCategory=1  TargetConfigNames=1  AlertOnError=1
host GetSettings has FilePath = 0        <-- and FilePath is set on that very item
```

`FilePath` is an **adapter** setting. The host declares `ADAPTER = "EnsLib.File.InboundAdapter"`, and
the adapter owns `FilePath`, `FileSpec`, `ArchivePath`, `CallInterval`, `Charset`. An audit that
consults only the host reports all five as orphans — false positives on the most commonly set values
in a file-based production, which is how a report gets ignored and then switched off. The valid set
is the **union**:

```
host GetSettings()  ∪  adapter GetSettings()      adapter = $parameter(host, "ADAPTER")
```

Measured both ways: `EnsLib.File.InboundAdapter` has all five; `EnsLib.File.OutboundAdapter` has
`FilePath` and `Charset` but **not** `FileSpec`, `ArchivePath` or `CallInterval` — correctly, those
are inbound-only. `EnsLib.HL7.MsgRouter.RoutingEngine` has `ADAPTER = ""` and no adapter half at all.

**The API that looks right and cannot be called.** `Ens.Config.DefaultSettings` has
`findIfSettingInThisClass(pClassname, pSettingName)` — exactly this question. Measured:
`ClassMethod = False`, `Private = True`, `Internal = True`. Calling it raises
`<METHOD DOES NOT EXIST>` rather than `<PRIVATE METHOD>`, because it is an *instance* method reached
as a classmethod — an error that sends you hunting for a typo in the name. Use `GetSettings()`, a
public ClassMethod on 412 host and adapter classes.

**What `GetSettings` fills**, because guessing the shape costs a round trip — a **two-level** array:

```
pSettings(":", <name>)                  every setting, flat — 57 for the FileService
pSettings(":localizedCategory", <cat>)  the category names
pSettings(<category>, <name>)           the same settings, grouped
```

Membership is a level-2 `$Data(pSettings(cat, name))` walk. The top level holds **categories**, so a
first attempt that `$Order`ed over it found nothing at all.

**And the report must refuse what it cannot read.** `Ens_Config.Item` is populated for *registered*
productions, so an uncompiled or misspelled production name reads as zero items — and an audit that
called that "nothing to report" would return a clean bill of health for a production it never looked
at. See §1.15 for the same defect in the pre-flight validator.

- **Validity.** Verified against IRIS for Health 2026.1 — compiled and executed.
- **Severity.** High (a never-read setting is silent, and a false-positive report is worse than none).
- **Example.** `examples/ch01_production/default-settings-audit.cls`,
  `examples/ch01_production/tdd-default-settings-audit.cls`

## 2. HL7 v2

### 1.17 Compiling a RecordMap does NOT generate its `.Record` class

Measured on IRIS for Health 2026.1, after compiling the whole example bank:

```
Example.RecordMap.Censo          exists = 1
Example.RecordMap.Censo.Record   exists = 0        <-- never generated
```

The definition compiles, the gate is green, `production-censo-intake.cls` names the map — and the
record class the prebuilt service must instantiate is **absent**, so that production could not have
processed a single record. This repo shipped it that way for every release that carried the map.

Nothing catches it. A compile gate compiles `.cls` files; generation is a separate step, and the
class that is missing is one no file declares. The symptom appears only at run time, and it **names
the wrong class**:

```
ERROR #5002: ObjectScript error: <CLASS DOES NOT EXIST>
  zGetObject+11^Example.RecordMap.Censo.1 *Example.Record
```

The missing class is `Example.RecordMap.Censo.Record`; the error says `*Example.Record`. So the one
clue points at a name that does not exist either, which is how this gets diagnosed as "the map is
broken" instead of "the map was never generated".

**What generates it**, and it is two different classes — not one, as is easy to assume:

| call | where it lives |
|---|---|
| `GenerateObject(pRecordMap, &pTargetClassname, &pStructure = 1)` | `EnsLib.RecordMap.Generator` |
| `SaveToClass()` — arity 0 | `EnsLib.RecordMap.Model.Record` |

`EnsLib.RecordMap.RecordMap` — the class the name suggests — has **neither**. `SaveToClass` also
exists on `Ens.Config.Production` and `EnsLib.RecordMap.Model.ComplexBatch` with different
signatures, so the name cannot be pattern-matched.

**`GenerateObject` is not idempotent.** With the record class already present it fails:

```
ERROR #5768: Class already exists: 'Example.RecordMap.Censo.Record'
```

Measured three times running — not a first-call-only condition. A bootstrap that simply calls the
generator therefore works exactly **once** and fails on every redeploy, which is the worst possible
schedule for finding out: the first deployment succeeds. Drop the class first, and report whether you
generated or regenerated.

**Two error messages that mislead**, both measured:

- For a name that is not a compiled class, the generator says `#5351: Class 'X' does not exist.` —
  correct.
- For a class that **is** compiled but is not a RecordMap, it says **the same thing** — which is
  false, and sends you looking for a missing class rather than at the name you mistyped. Check
  `%Extends("EnsLib.RecordMap.RecordMap")`, not mere existence, and say which is wrong.

**`GetObject` is on the map class**, inherited from `EnsLib.RecordMap.RecordMap`. The generated
`.Record` class extends `EnsLib.RecordMap.Base`, which does **not** have it — so calling it there
raises `<METHOD DOES NOT EXIST>`, the same error shape as an ungenerated map for a different reason.

**On character encoding**, the honest result: the mojibake this was expected to demonstrate **does not
reproduce** on an instance whose default encoding already handles UTF-8. Real UTF-8 bytes in a file,
read through `%IO.FileStream`, gave `'Ángel Muñoz'` (11 characters) both with `CharEncoding` unset and
with `CharEncoding="UTF8"`. That is not a refutation — it is the host-dependence §1.11 already warns
about, demonstrated. Set the encoding explicitly and the question does not arise; rely on the default
and the answer depends on the host. (A `%IO.StringStream` is not a substitute for this measurement: it
has no byte-to-character boundary, so setting an encoding on it translates text that was already
decoded.)

- **Validity.** Verified against IRIS for Health 2026.1 — compiled and executed.
- **Severity.** High (the production is unusable and every gate is green).
- **Example.** `examples/ch01_production/recordmap-generate-bootstrap.cls`,
  `examples/ch01_production/tdd-recordmap-getobject-encoding.cls`

### 1.18 `RecoverProduction()` returns `$$$OK` having done nothing — verify the STATE, not the status

**State codes**, from the `$$$eProductionState*` macros: **1 Running, 2 Stopped, 3 Suspended,
4 Troubled**. State 3 is the one that blocks every subsequent `StartProduction` in the namespace.

**`RecoverProduction()` returns `$$$OK` from any state.** Measured on IRIS for Health 2026.1:

| before | `RecoverProduction()` | after |
|---|---|---|
| Stopped (2) | `$$$OK` | still **Stopped (2)** |
| Running (1) | `$$$OK` | still Running (1) |

It takes **no arguments** — there is nothing to get wrong and nothing to check. So a helper that
reports from the status alone emits

```
{"state":"2","success":true}
```

for a production that is not running: `success` is true because the API said so, and the state is the
one nobody read. A clean status is the API's word for what it *attempted*, never evidence of the
outcome — read the state back.

**And `RecoverProduction` does not clear a Suspended production.** Only `CleanProduction` does. That
matters because state 3 blocks every start, so "recover" is precisely the wrong reflex for the one
state that most looks like it needs recovering.

**The ladder**, in the order that makes each answer usable:

1. **Ask first** — `GetProductionStatus(.name, .state)`. Three of the four states need different
   treatment, so the action depends on the answer.
2. **Classify the refusal.** Already-running, running-a-different-one, Suspended and missing-class are
   four different problems; one "could not start" for all four sends the reader to the wrong fix.
3. **Suspended needs `CleanProduction`, not `Recover`.**
4. **Verify, then report** — every verdict ends with a state read back from the instance.

**Two API shapes worth knowing**, both measured:

- `StartProduction(pProductionName = {$GET(^Ens.Configuration("csp","LastProduction"))})` **defaults
  to whatever was started last**. Called with no argument it starts the previous production, which on
  a shared instance is somebody else's. Always pass the name.
- `RecoverProduction()` takes none, `CleanProduction(pKillAppDataToo)` one,
  `StopProduction(pTimeout=10, pForce=0)` and `RestartProduction(pTimeout=10, pForce=0)` two. Easy to
  transpose, and none of it is compile-checked.

**One claim did not reproduce**, recorded so it is not carried forward. A wait-for-Running loop is
usually justified with "`StartProduction` returns before Running". Measured on a four-item production:
`StartProduction` returned `$$$OK` and the state read **1 (Running)** immediately, with no settle
time. It may return early for a large production or one with slow hosts — unmeasured — so a bounded
wait is reasonable, but it is defensive rather than demonstrated.

- **Validity.** Verified against IRIS for Health 2026.1 — compiled and executed against live productions.
- **Severity.** High (a recovery helper reports success while the production is still down).
- **Example.** `examples/ch01_production/production-lifecycle-helper.cls`,
  `examples/ch01_production/tdd-production-lifecycle.cls`

### 1.19 MLLP: which timeout is a Host setting and which is an Adapter one

A setting on the wrong `Target` is **not applied** — the default stays in force, with no error and no
log line. MLLP makes that unavoidable because one item carries two timeouts that live on opposite
sides. Measured per setting (`$parameter(host, "ADAPTER")`, then which class declares the property):

| item | setting | lives on |
|---|---|---|
| `EnsLib.HL7.Service.TCPService` | `Port`, `LocalInterface` | **Adapter** |
| | `AckMode` | **Host** |
| `EnsLib.HL7.Operation.TCPOperation` | `Port`, `ResponseTimeout` | **Adapter** |
| | `FailureTimeout`, `ReplyCodeActions` | **Host** |

`ResponseTimeout` is the adapter waiting for an ACK on the wire; `FailureTimeout` is the host deciding
when to stop retrying. Same item, opposite sides.

**Three defaults worth overriding deliberately**, each measured:

| setting | default | why it matters |
|---|---|---|
| `FailureTimeout` | **-1** (origin `EnsLib.HL7.Operation.Standard`) | -1 retries **for ever**. An unreachable peer produces no failure, just a growing queue. See §1.8. |
| `ReplyCodeActions` | **`""`** (origin `EnsLib.HL7.Operation.ReplyStandard`) | empty leaves an application NACK (AE/AR in MSA-1) **suspended** rather than errored — §1.7's "looks like an error but isn't". |
| `ResponseTimeout` | 30, on the adapter | state it explicitly so the reader can see it is **shorter** than `FailureTimeout`, per §1.9. |

`AckMode` is a Host setting whose measured default is `"Immed"` — the service ACKs on receipt, not
after processing. Right for throughput, wrong if the sender treats the ACK as proof of persistence;
state it rather than inherit it, because it is a contract with the sender.

**Because a wrong target is silent, check it structurally.** For every setting of every item, compare
its `Target` with the side the property actually lives on — the production definition is readable via
`Ens.Config.Production.%OpenId()` → `.Items` → `.Settings` → `.Name/.Target/.Value`. A sweep costs no
more than checking the four settings anyone would think to check, and it keeps working as the
production grows. Such a sweep is only evidence if it can fail: feed it one deliberately mis-targeted
setting and require a finding.

- **Validity.** Verified against IRIS for Health 2026.1 — compiled, every setting's target measured.
- **Severity.** High (a mis-targeted setting is never applied and never reported).
- **Example.** `examples/ch02_hl7v2/production-hl7-mllp.cls`,
  `examples/ch02_hl7v2/routing-rule-hl7-mllp.cls`,
  `examples/ch02_hl7v2/tdd-mllp-setting-targets.cls`


### 1.21 RecordMap field types are not per-record validation, and what they do instead differs by type

Putting `%Integer` or `%Date` on a RecordMap field looks like declaring a constraint. It is not. What it
actually does depends on which type you picked, and none of the outcomes is a rejection you can route.

Measured on a four-field delimited map, `GetObject` followed by `%ValidateObject()`:

| record | `GetObject` | value stored | `%ValidateObject` |
|---|---|---|---|
| `P1,12,64000,ICU` | OK | `Beds = 12` | OK |
| `P2,ABC,64000,ICU` | **OK** | **`Beds = "ABC"`** | **ERR `#7207`/`#5802`** |
| `P3,,64000,ICU` | OK | `Beds = ""` | **OK** — empty is a legal `%Integer` |
| `P4,12,NOTADATE,ICU` | **raises `<ZODAT>`** | no object at all | — |
| `P5,12` (too few) | OK | `Admitted = ""`, `Ward = ""` | OK |
| `P6,…,EXTRA,MORE` (too many) | OK | extras **discarded** | OK |

**`%Integer` is permissive at parse and strict at save.** `GetObject` returns `$$$OK` and puts the literal
`ABC` into an `%Integer` property. Only `%ValidateObject()`/`%Save()` objects, with `#7207 Datatype value
'ABC' is not a valid number` wrapped in `#5802 Datatype validation failed on property …:Beds`. By then the
record is already a message.

**`%Date` is strict at parse and fails badly.** It raises `<ZODAT>` inside the generated
`AdmittedDisplayToLogical`, surfaced as `#5002 ObjectScript error`. The error names a generated method —
not your field, not your file, not the record. This is the only case that matches the folklore that a bad
record "never becomes a message", and the price is an error nobody can act on.

**Field count is not checked at all.** Too few fields leaves the rest empty; too many **discards** the
extras. No status, no log entry, no exception, and `%ValidateObject()` is content. Silent data loss.

**First, decide whether per-record validation is needed at all (#436).** It earns its code only when the
spec sends invalid records somewhere different from valid ones: an error folder, a correction queue, a
reply to the sender. When a bad record only has to be refused and an administrator told, validate
nothing. Keep the fields `%String` through the map (the table above is why), convert in the DTL, and let
the destination refuse the row. An ODBC/JDBC-mode INSERT into a `DATE` column rejects every impossible
date with an error that names the value. Measured on IRIS for Health 2026.2:

| value inserted | result |
|---|---|
| `1958-02-28` (positive control) | stored |
| `1958-02-31`, `1958-04-31`, `2023-02-29` | **`SQLCODE -146`** `'1958-02-31' is an invalid ODBC/JDBC Date value` |
| `32/01/1958` | **`SQLCODE -146`**, same message |

PostgreSQL's `date` type refuses them too. The BO returns that error, and `AlertOnError=1` on it hands
it to `Ens.Alert`. The outcome is the same as in a validated flow, without `Valido`/`ErrorMotivo`, a
FunctionSet of predicates, a valid/invalid branch in the rule, or the tests all of those need. A workshop
cohort that applied the validated pattern by default produced 130 `Valido`, 56 `ErrorMotivo` and 241
custom validators for an exercise whose reference solution has none (#436).

Two limits. This holds only where the destination **enforces** the type: a `VARCHAR` column or a file
stores `1958-02-31` as given. And it is the INSERT that refuses, not SQL date conversion in general:
`SELECT CAST('1958-02-31' AS DATE)` returns `1840-12-31` with `SQLCODE 0`, so a "validate it in SQL
first" check built on `CAST` passes every impossible date.

**When invalid records ARE routed**, validate **per record in the transform**, where a failure is a
message you can route:

- every record becomes a message, so Visual Trace has something to show;
- a bad one carries `IsValid = 0` and a `Problems` string, so a routing rule can send it to an error
  operation and a human can read the reason;
- the raw text is preserved beside the verdict, because the person fixing it needs the original;
- the typed property is filled **only** once the checks pass, so no consumer reads a value the transform
  already rejected;
- reasons accumulate — a record with three problems reports three, or fixing one just reproduces the
  rejection.

**Checking a date without raising takes two specific arguments**, both measured. `$ZDateH(value, 5, , , ,
, , , -1)`: **format 5** is the one that parses `YYYY-MM-DD` (`"2026-09-19"` → `67832`), and the **ninth**
argument `-1` makes it return `-1` instead of raising. `$ZDateH(v, 1)` raises `<ILLEGAL VALUE>` even on a
valid date, and there is no format `-1`. An earlier draft passed the wrong format *and* ten arguments and
**compiled clean** — §6.20's point, again.

**Two harness requirements, each of which produced identical results across every case** — the shape of a
broken measurement rather than a finding:

- `GetObject` wants an **`%IO.`** stream (the service's own signature reads `pStream As %IO.DeviceStream`).
  Handed a `%Stream.GlobalCharacter` it fails with `<PROPERTY DOES NOT EXIST> *Name`, naming neither the
  stream nor the requirement.
- an `%IO.StringStream` is left positioned at the end by `Write()`, so without `Rewind()` every case
  returns `<EnsRecordMap>ErrStreamAtEnd`.

**And a trap that silently disables setup entirely.** `%UnitTest.TestCase` declares the **unprefixed**
hooks — `OnBeforeAllTests`, `OnAfterAllTests`, `OnBeforeOneTest`, `OnAfterOneTest`. A `%`-prefixed spelling
compiles clean as dead code that is never called, and the suite then runs with no setup. Grepping for it
found the same mistake in already-shipped material: `tdd-wsdl-reader-signature.cls` (§6.20) had a
`%OnAfterAllTests` that never ran, so its temp WSDL file survived every run. Both are corrected.

- **Fixture note.** This section uses `Example.RecordMap.CensoTyped`, a separate map, rather than adding a
  typed field to `Example.RecordMap.Censo`. Censo's four fields are all `%String` so it cannot show a type
  failure — but it is referenced by §1.11, by the `GetObject` sections and by its own test, and editing a
  gated artefact to serve a different section is the wrong trade.
- **Source.** Verified against IRIS for Health Community 2026.1, 2026-09-19: six record shapes parsed
  through a generated record class, each followed by `%ValidateObject()` and `%Save()`; `$ZDateH` compared
  across four argument forms; the transform run on seven inputs.
- **Validity.** Still valid.
- **Severity.** High — the type gives you either a value you did not want or an exception you cannot route.
- **Example.** `examples/ch01_production/recordmap-typed-fields-fixture.cls`,
  `examples/ch01_production/msg-censo-validated.cls`,
  `examples/ch01_production/dtl-censo-validate-flags.cls`,
  `examples/ch01_production/tdd-censo-validate-flags.cls`

### 1.20 Scheduling with `%SYS.Task.Definition`, and the purge settings that do not purge

§5.2 offers two routes to scheduled work and prefers the native task framework for greenfield. The
adapter route has an artefact (`adp-scheduler-inbound-adapter.cls`); the task route had none.

**The superclass is `%SYS.Task.Definition`.** `%SYS.TaskSuper` also exists, is `%Persistent`, and has
**no `OnTask`** — so it survives a "does this class exist?" check and then never runs anything. Measured:
`OnTask` is declared on `%SYS.Task.Definition` and on nothing else. It is a BANNED token in tier 1.

The contract, from the dictionary: `OnTask()` takes **no arguments** and returns `%Status`; plus
`GetTaskName()`, `OnSubmit(&pID, pSubmit)`, and `GetSettings()`/`SetSettings()`, which is how your own
properties get rendered in the Portal. The superclass brings only `%RunDate` and `%RunTime` — everything
else the task declares itself.

**The line that matters is the dispatch.** An `OnTask()` that evaluates its schedule and returns
`$$$OK` without calling `ProcessInput` is the canonical silent failure: the Task Manager shows a
successful run, "Last Finished" advances, the Event Log is empty, and nothing is produced. Same shape as
§5.2's adapter trap, different framework.

**Two objects, two namespaces.** `%SYS.Task` is the *schedule* and is `%SYS`-scoped; the work class is
named by its `TaskClass` and lives in the **interop** namespace. `Ens.Util.Tasks.Purge` is not mapped
into `%SYS` — so reading its properties after hopping there returns **zero rows with `SQLCODE 100`**,
which a `< 0` check does not catch and which reads as "this class has no settings". Hop for the schedule,
stay put for the work. (See §11.13 for `New $Namespace`.)

**The spelling is `NumberOfDaysToKeep`.** There is no `NumDaysToKeep` anywhere — measured, zero rows,
with a positive control returning the two classes that carry the long name (`Ens.Util.Tasks.Purge` and
`Ens.Util.Tasks.PurgeMessageBank`). Setting a property that does not exist on a `%SYS.Task` is not an
error; it is a value that goes nowhere.

**And the defaults that make a scheduled purge look broken**, read off `Ens.Util.Tasks.Purge`
(which itself extends `%SYS.Task.Definition`):

| setting | default | |
|---|---|---|
| `TypesToPurge` | **`"events"`** | **not messages** — the default purge removes Event Log rows only |
| `BodiesToo` | **`0`** | message bodies **survive** a message purge |
| `NumberOfDaysToKeep` | `7` | |
| `KeepIntegrity` | `1` | will not split a session; a long-running session pins everything in it |
| `BitMapPurgeMaxDuration` | `600` | |

So "I scheduled the purge and the database still grows" has two ordinary explanations before anything is
wrong: `TypesToPurge` never included messages, and `BodiesToo` left every body behind. Both are
one-word settings and neither reports anything. `KeepIntegrity = 1` is the third and the one to leave
alone — a purge that removed nothing on a busy instance is usually this working correctly.

The schedule's own magic numbers, from their own `VALUELIST`/`DISPLAYLIST`: `TimePeriod`
`0=Daily 1=Weekly 2=Monthly 3=Monthly Special 4=Run After 5=On Demand`; `DailyFrequency` `0=Once 1=Several`.
`Settings` is a `%Binary` `$List` of alternating name/value pairs — measured by round-tripping a real
task and reading it back.

- **Source.** Verified against IRIS for Health Community 2026.1, 2026-09-19: every signature and default
  from the dictionary, the schedule by creating, reopening and deleting a real `%SYS.Task`.
- **Validity.** Still valid.
- **Severity.** High — a task that dispatches nothing looks like a task that ran, and the default purge
  settings remove almost nothing.
- **Example.** `examples/ch01_production/task-definition-scheduled-bs.cls`,
  `examples/ch01_production/purge-task-schedule.cls`,
  `examples/ch01_production/tdd-scheduled-task.cls`
### 2.1 Use a custom HL7 schema for non-standard partner messages

When a partner emits ER7 messages that deviate from the published HL7 standard (e.g., `SQM_S25` / `SRM_S25` missing `RGS` segment), define a custom HL7 schema based on v2.5 in the Portal, redefine just the affected messages, and set the BS's `MessageSchemaCategory` setting (Portal: “Message Schema Category”) to that schema name.

- **Validity.** Still valid.
- **Severity.** Medium.

### 2.2 HL7 schema changes are NOT auto-exported to source control

Custom HL7 schemas edited in the portal are stored in the namespace and are NOT auto-exported by SVN/git integration. You must manually `Export` to the SVN root after each edit. Failure to do so produces silent loss-of-work on environment refresh.

- **Validity.** Still valid.
- **Severity.** High (silent loss-of-work risk).

### 2.3 Escape special characters when constructing HL7 v2 strings

Ensemble auto-escapes HL7 v2 special chars when it generates the message itself (e.g. a system-generated NACK). When you build an HL7 message manually (e.g. a custom NACK in a BP catch), you must escape `| ^ ~ \ &` and CR/LF as `\F\ \S\ \R\ \E\ \T\ \X0D\\X0A\` via a helper like `Demo.UTL.FunctionSet.FormataTextPerHL7v2(<text>)` (or any equivalent). Inverse: `DesformataTextDesdeHL7v2`.

- **Why.** Without escaping, a `|` inside a free-text field collapses the segment structure and the receiver gets a malformed message.
- **Validity.** Still valid.
- **Severity.** Medium.
- **Example.** `examples/ch02_hl7v2/hl7v2-escape-functionset.cls`

### 2.4 Lab device integration: heterogeneous-vendor HL7 routing requires DTs in BOTH directions

When integrating with a lab analyzer / device vendor (Roche, Suitestensa, Cobas Pure, etc.), even directions that look like passthrough need a DT. Concrete example (Roche → SAP at a hospital site for OUL^R21): truncate `MSH-7` from `YYYYMMDDHHMMSS.fff` to `YYYYMMDDHHMMSS` (SAP rejects ms variant), re-order segments (move `SAC` to after `PV1`), copy technique code into `PID-2` and `PID-9` because SAP keys on those fields.

- **Validity.** Still valid.
- **Severity.** High.

### 2.5 Lab device integration: document every port pair per environment

Lab device integrations have asymmetric port pairs, often differing PRE vs PRO. Document every port pair in a single integration table per environment — don't hide it in BS/BO settings only. Don't expect symmetry: at one hospital site, PRE and PRO differ on the SAP-side port.

- **Validity.** Still valid.
- **Severity.** Medium.

### 2.6 HL7 v2 in XML form: use `intersystems-ib/Healthcare-HL7-XML`

When you need to handle HL7 v2 in XML form (e.g. carry it inside a SOAP MessageBody, or store it as XML in a non-IRIS system), use the public `intersystems-ib/Healthcare-HL7-XML` package rather than reinventing the conversion.

Test fixtures shipped with the helper package (useful as templates):

- `2.5_OBX5-ST.hl7.xml` — typical OBX-5 string-type result
- `2.5_ORMO01.hl7.xml` — order entry
- `ITB_ADTA01-EscapeField.hl7.xml` — ADT with field-escape characters (notorious bug source in custom parsers)
- `ITB_OBX5.hl7.xml` — alternate OBX-5
- `ITB_ORU-Inmutable.hl7.xml` — observation result with the "immutable" rule
- `ITB_ORUR01-FT.hl7.xml` — ORU-R01 with formatted-text segments

- **Validity.** Still valid; repo is actively maintained.
- **Severity.** Medium.

### 2.7 Mirth → Ensemble migration: don't translate channels 1:1

When migrating from Mirth, do NOT translate channels 1:1 into Productions. Group related channels (by upstream system, message family, or business process) into a single Ensemble production with shared message classes and routing tables. The Mirth-style "channel = entire flow" pattern is cheap to write but wastes Ensemble's strength (shared types, central router, common alerting).

| Mirth | Ensemble |
|---|---|
| Channel | Business Service + Business Process + Business Operation chain |
| Source + adapter | BS + adapter |
| Filter | router rule |
| Transformer | DT |
| Destination | BO |
| Postprocessor | post-execute hook (less natural in Ensemble; usually re-implemented as an additional BO step) |

- **Validity.** Still valid.
- **Severity.** Medium.

### 2.8 Rhapsody → Ensemble: parallel-run with byte-equal-diff acceptance criterion

When migrating between two HL7 engines (Rhapsody → Ensemble), run them in parallel with three namespaces:

- `PROD` — current production (customer-managed) — keeps running for legacy integrations
- `PROD-MIG` — migrated production (vendor-managed) — receives messages flagged `PENDIENTE_MIG`
- `PROD-MIG-DIFF` — comparator namespace — receives outputs from BOTH engines; compares messages for exact equality

Acceptance criterion: messages generated by `PROD-MIG` MUST be byte-equal to those generated by Rhapsody. After validation, import `PROD-MIG` into `PROD`, decommission `PROD-MIG-DIFF`. **Caveat:** during parallel, the upstream HL7 Filler/Service load doubles.

- **Validity.** Still valid.
- **Severity.** High.

### 2.9 ORM/SQL adapter: synchronous chain when source rows have ordering dependencies

When source-system rows have ordering dependencies (e.g. a "Reprogramacio" cannot be applied before its "Programacio"), prefer a synchronous BS → BP → BO chain over async messaging. The BO that writes to the source system uses `AutoCommit=0` so it can roll back row changes if the downstream call fails. Document the trade-off (throughput vs. correctness) explicitly.

- **Validity.** Still valid.
- **Severity.** Medium.

---

### 2.10 HL7 file intake — the prebuilt HL7 service and the HL7-SPECIFIC router

No custom Business Service: configure `EnsLib.HL7.Service.FileService`. Two settings carry the
whole design.

**`MessageSchemaCategory` gives every parsed message its DocType.** Unset, the message arrives with
no schema and symbolic field names stop resolving *everywhere downstream* — a segment inherits its
DocType from the message, so one missing setting silently degrades every DTL to numeric paths.

**The router must be `EnsLib.HL7.MsgRouter.RoutingEngine`, not the generic engine** (CR-6). The
generic one transports an `EnsLib.HL7.Message` perfectly well, so an end-to-end test passes either
way; what it loses is schema validation in the rule editor and `{MSH:9.1}` path syntax. The failure
is invisible until someone tries to write a rule. Pair it with `Validation="dm"` so a malformed
message reaches the `BadMessageHandler` instead of flowing on.

- **Source.** Workshop cohort 2026-09; verified against 2026.1.
- **Validity.** Still valid.
- **Severity.** High — both failures are silent and both survive a green test.
- **Example.** `examples/ch02_hl7v2/production-hl7-intake.cls`

### 2.11 Symbolic HL7 field paths — and why an empty result proves nothing

**Address segments and fields BY NAME, not by position.** `MSH:MessageType.MessageCode` rather than
`MSH:9.1`; `PV1:PatientClass` rather than `PV1:2`. A positional path is correct and unreadable, and
HL7 work is reviewed by eye — the reviewer who has to decide whether `PV1:3` is the right field is
the person the name is for. Names also survive a schema revision that renumbers nothing but tells
you, at the point of use, what you are reading.

Measured on the stock 2.5 schema:

| positional | named |
|---|---|
| `MSH:9.1` | `MSH:MessageType.MessageCode` |
| `MSH:9.2` | `MSH:MessageType.TriggerEvent` |
| `MSH:10` | `MSH:MessageControlID` |
| `MSH:6` | `MSH:ReceivingFacility` |
| `PV1:2` | `PV1:PatientClass` |
| `PV1:3` | `PV1:AssignedPatientLocation` |
| `PID:3.1` | `PID:PatientIdentifierList(1).IDNumber` |
| `PID:5.2` | `PID:PatientName(1).GivenName` |

Three rules that come with it, all measured:

1. **You cannot mix.** `MSH:MessageType.1` is **invalid** — naming the field obliges you to name the
   component too. Name the whole path or none of it.
2. **Names are case-insensitive.** `MSH:messagetype` and `MSH:MessageType` both resolve; the schema
   stores the lowercase form, and CamelCase is what reads well in a transform.
3. **A DocType must be assigned**, or only positional paths resolve — see the fixture rules below.

**Discovering a name — do not guess it.** `##class(EnsLib.HL7.Schema).GetFieldNameFromNumber(category,
segment, number)` is authoritative: `("2.5","PV1",2)` returns `patientclass`. Note the gap, measured:
it returns **empty for repeating fields** (`PID:3`, `PID:5`, `OBX:5`), so for those read the name off
the Schema Editor or confirm a candidate with `GetValueAt` and check the status. `GetFieldNumberFromName`
does the reverse when you are reading someone else's positional code.

**Where a name is not the answer at all: a routing rule's match.** Constrain on `docCategory` /
`docName` rather than comparing any MSH field, named or numbered — that is conformance criterion
CR-5, and it is a stronger statement than this section: the named form is better than the numbered
one, and not matching on MSH at all is better than both.


The mechanism has two traps, and both are silent.

**The compiler cannot check a path.** Measured on 2026.1: a DTL compiles identically with
`{PID:PatientName(1).FamilyName.Surname}` and with `{PID:PatientNameXX(1).FamilyName.Surname}`,
which resolves to nothing. Tier 2 is green on both. Only running the transform and asserting an
output field separates them.

**An empty result is ambiguous.** Measured with `GetValueAt` on one ADT^A01:

| path | value | status |
|---|---|---|
| `PID:PatientIdentifierList(1).IDNumber` | `12345` | OK |
| `PID:PatientIdentifierList(1).ID` | `""` | **ERROR** — `PropertyPath … is invalid` |
| `PID:PatientID` — a real field, empty in this message | `""` | **OK** |

A mistyped path and a legitimately empty field both yield `""`. The status is the only
discriminator — and the two-argument `GetValueAt(path)`, which is the form everyone writes and the
form a DTL `<assign>` generates, **discards it**. This is why "the assertion passed on an empty
string" is the characteristic way an HL7 transform is wrong.

Note `.IDNumber`, not `.ID`: the field name is right and the obvious component name is wrong, so
guessing the second half of a path fails the same silent way as guessing the first.

**Fixture rules, all measured:** `ImportFromString` is a classmethod whose third argument is
`pConfigItem`, *not* a schema category; segments are separated by `$Char(13)`; and **DocType is
empty after import** — it must be set with `DocTypeSet("2.5:ADT_A01")` or every symbolic path
returns `""` and the test passes on empty strings.

Set `Parameter REPORTERRORS = 1` on the transform so an unresolvable path is reported rather than
absorbed into the same `""` an empty field produces. And prefer `create='copy'` for a
normalisation step: `create='new'` starts from an empty message and silently drops every segment
you did not explicitly assign.

- **Source.** Bank audit 2026-09-18; the bank's only DTL was object→object in an HL7-first plugin.
- **Validity.** Verified against IRIS for Health 2026.1 using the stock 2.5 schemas.
- **Severity.** High — the failure is an empty field, which is also what success looks like for an optional one.
- **Example.** `examples/ch02_hl7v2/dtl-hl7-symbolic-paths.cls`

## 3. HL7 v3 / CDA

### 2.12 A search table indexes nothing until it is assigned — and its props live in the BASE extent

Every failure in this area returns an **empty result set**, so the work is separating "nothing
matched" from "nothing was indexed" from "the query could never have matched".

**The four join shapes.** Measured on one indexed message — identical data, four different answers:

| join | rows |
|---|---|
| `p.PropId = st.PropId AND p.ClassExtent = 'EnsLib.HL7.SearchTable'` | **8** — correct |
| `p.ID = st.PropId` | **0** — silent zero |
| `p.PropId = st.PropId AND p.ClassExtent = '<your subclass>'` | **0** — silent zero |
| `p.PropId = st.PropId` (no `ClassExtent`) | **12** — over-counts |

`Ens_Config.SearchTableProp.ID` is composite (`EnsLib.HL7.SearchTable||MSHControlID`), so comparing
it to an integer `PropId` can never match. The subclass form fails because **a subclass gets no
extent of its own**: every HL7 search table registers into the shared base extent, so the
`ClassExtent` to join on is the base class name, never the class you wrote. And omitting
`ClassExtent` joins across every search table in the namespace — `PropId 1` exists in six extents
(ASTM, EDIFACT, X12, EDI.XML, HL7, XML) — so the count inflates and `Name` comes from whichever
extent won. Two silent zeros and one over-count; none of them raises anything.

**Three consequences of that shared extent**, all measured:

- **Prop names are namespace-global.** Two search tables declaring the same `PropName` with
  different paths fail at compile with `<EnsSearchTable>PropCollision`, and prop names therefore need
  a prefix if more than one search table will ever exist.

  **Loud, but only fine while both classes still exist.** The registration row OUTLIVES the class.
  Measured: create a search table with a prop, `iris_doc(mode=delete)` the class, and the
  `Ens_Config.SearchTableProp` row is still there — `ZZQ362.ST.A~EnsLib.HL7.SearchTable`. Declare the
  same `PropName` from a new class and the collision names the **deleted** one:

  ```
  <EnsSearchTable>PropCollision: SearchTable property collision: Property 'ZzqShared' in class
  'ZZQ362.ST.B' cannot override the definition from class 'ZZQ362.ST.A'
  ```

  `ZZQ362.ST.A` is not in the namespace and not on disk, so the message sends you looking for a class
  that is not there — `%Dictionary`, `^oddDEF`, a stale export. Nothing is wrong with the class you
  just wrote. **The fix is to delete the orphan row**, which is the one place this repo reaches into
  an `Ens_Config` table directly:

  ```sql
  DELETE FROM Ens_Config.SearchTableProp WHERE ClassDerivation LIKE 'Old.Class.Name~%'
  ```

  This is why renaming a search table is not a rename: it is a new registration plus an orphan.
  `scripts/validate_examples.py` carries the same deletion for exactly this reason — staging a
  SearchTable snippet under a new name would otherwise fail the next run on a class the run deleted
  itself.
- **A name matching a vendor prop is silently reused.** Declaring `PropName="PatientID"` binds to the
  vendor's `PropId 4` and your path is ignored. No error.
- **PropIds are assigned namespace-wide** and are not stable across environments. Resolve by `Name`.

**Symbolic paths work here, and both halves must be right.** Measured on a DocType'd ADT^A01:

```
[PID:PatientIdentifierList().IDNumber]   '12345'    <- correct
[PID:PatientIdentifierList().ID]         INVALID    <- field right, COMPONENT wrong
[PID:PatientIDInternalID().ID]           INVALID    <- that is the 2.3 field name
[PID:PatientName().FamilyName]           'DOE'
[MSH:MessageType.MessageCode]            'ADT'
```

A bad path does not fail the compile. `IndexDoc` indexes the props that resolve, returns an error
naming the bad `PropertyPath`, and omits that one prop — so the table looks populated and one column
is quietly always empty. **Check `IndexDoc`'s `%Status`.**

**And a symbolic search table indexes none of its own props for a message with no DocType.** Same
message, both ways:

```
DocType = '2.5:ADT_A01'   IndexDoc = OK       8 rows   all four declared props present
DocType = (none)          IndexDoc = ERROR    4 rows   NONE of them; only the vendor props
```

Four rows is the cruel part: the table is not empty, so nothing looks broken, and a search on your
own prop returns nothing while the message sits there indexed. `DocType` is empty after
`ImportFromString` and must be set with `DocTypeSet()` — see §2.11.

**A limit on the name-first rule.** `GetFieldNameFromNumber("2.5", "PID", n)` returns a name for 1,
2, 7, 8 and 18, and **empty** for 3, 5 and 11 — the repeating fields. Empty does not mean there is no
usable name: `PatientName` resolves for PID-5 and `PatientIdentifierList` for PID-3, both of which
the function declines to report. The lookup is a floor, not a ceiling. (Note the category argument is
`"2.5"`, **not** the DocType `"2.5:ADT_A01"` — passing a DocType returns empty for everything, which
looks exactly like the repeating-field case.)

**Where to assign it.** `SearchTableClass` is a `Target="Host"` setting on services and operations
(origin `EnsLib.HL7.Service.Standard` / `.Operation.Standard`) and does **not exist** on
`EnsLib.HL7.MsgRouter.RoutingEngine` — there is no third place. Assign it on the inbound service to
record what arrived and on the operation to record what was actually sent; the outbound half is the
one you need when a receiver says it never got the message.

- **Validity.** Verified against IRIS for Health 2026.1 — compiled and executed.
- **Severity.** High (every defect here reads as missing data).
- **Example.** `examples/ch02_hl7v2/searchtable-hl7-adt.cls`,
  `examples/ch02_hl7v2/tdd-searchtable-rows-landed.cls`, and the two `SearchTableClass` settings in
  `examples/ch02_hl7v2/production-hl7-intake.cls`

### 2.13 Headless HL7 schema bootstrap — a dropped override falls back to the base, it does not linger

**The only headless path** is `EnsLib.HL7.SchemaXML`: `Import(pFile, *pCategoryImported,
pForceCategory = "")`, `Export(pCategory, pFile)`, and an often-missed
`GetImportCategory(pFilename)` which reads a file's category name without importing it. `Import`
takes a **file**, so a grammar carried in `XData` has to be written out first. The plausible
neighbour `EnsLib.HL7.Util.SchemaDocument` **does not exist** — subclassing it is an anti-pattern
because the class is not there.

**There is no platform `RemoveSchema`.** Searching the whole class dictionary for that name returns
nothing. Removal is a two-global kill — `^EnsHL7.Schema(cat)` **and** `^EnsHL7.Description(cat)` —
and both matter: `CategoryExists` reads the first, so killing only the second leaves the category
registered while its descriptions vanish.

**A re-import cleans; it does not leave the old definitions behind.** Measured three ways:

```
import a category defining ZAL                      ZAL  -> 'Cat:ZAL'
re-import the SAME category with ZAL renamed,        ZAL  -> (empty)      gone, not lingering
  with NO removal in between                         ZAL2 -> 'Cat:ZAL2'
drop a MessageType override and re-import            ^EnsHL7.Schema(cat,"MT","ADT_A04") absent
```

**But the silent failure is real — it is inheritance, not staleness.** A category declared
`base='2.5'` inherits, so a dropped override does not resolve to empty; it falls through:

| resolution on a category `Example_2.5` with `base='2.5'` | result |
|---|---|
| `ResolveSegNameToStructure(cat, "", "ZAL", .sc)` — overridden | `Example_2.5:ZAL` |
| … `"PID"` — inherited | `2.5:PID` |
| … `"ZZZ"` — unknown | *(empty)* |
| `ResolveSchemaTypeToDocType(cat, "ADT_A01", .sc)` — overridden | `Example_2.5:ADT_A01` |
| … `"ADT_A04"` — **not** overridden | **`2.5:ADT_A01`** |
| … `"NOSUCHTYPE"` | *(empty)* |

`ADT_A04 → '2.5:ADT_A01'` is the line to remember. Not empty, not an error: a DTL bound to
`Example_2.5:ADT_A04` silently gets the **base's** structure, and **the prefix is the only signal**.
So after a re-import, verify the things you **overrode**, not just the things you added — an addition
that failed to import resolves to empty and fails loudly, while a lost override answers plausibly
from the base.

Removing before importing is still worth doing, for a different reason than "avoiding stale
definitions": it makes the result **deterministic**. A re-import over an existing category is an
overwrite whose outcome depends on what was there; killing first means the category is exactly the
XData and nothing else.

**Two arities**, and the first one's second parameter is genuinely named `pDummy`:

```
ResolveSegNameToStructure(pSchemaCategory, pDummy As %String = "", pSegName, *pStatus)
ResolveSchemaTypeToDocType(pSchemaCategory, pTypeName, *pStatus, pDocTypeResolution = "")
```

Assume three arguments on the first and the segment name lands in the dummy slot.

- **Validity.** Verified against IRIS for Health 2026.1 — compiled and executed end to end.
- **Severity.** High (a category answering from the base looks correctly imported).
- **Example.** `examples/ch02_hl7v2/schema-bootstrap-sqlproc.cls`,
  `examples/ch02_hl7v2/tdd-hl7-schema-registration.cls`

### 2.14 Repeating segments: iterate by index, and the group path fails with an error status

**The worst failure mode here is a successful transform that processed nothing.** A loop whose bound is
wrong, or whose filter never matches, leaves the target collection empty and returns `$$$OK`: the
message completes, the Visual Trace is clean, and nothing surfaces. So a test for this pattern must
assert a **count**, not an absence — an assertion of the form "the transform did not error" passes
against a transform that did nothing at all. Measured: a message with no `OBX` transforms cleanly to an
empty list, and the only thing distinguishing that from a broken loop is the number of entries.

**Iterate by index and filter by name.** `source.SegCount` bounds it, `seg.Name` selects. And in a
**grouped** message that is not merely how you enumerate repeats — it is how you reach anything below
the top level at all, single segments included. Measured on a 2.5 `ORU_R01`, where `PID` sits inside
`PATIENT_RESULT → PATIENT`:

| path | result |
|---|---|
| `GetSegmentAt(i)` for `i = 1..SegCount`, filtering `Name="OBX"` | reaches all three repeats |
| `GetSegmentAt("OBX(1)")` | no object, **error status** |
| `GetValueAt("OBX(1):3.2")` | `""`, **error status** |
| `PID:3.1`, `PID:PatientIdentifierList(1).IDNumber`, `PID:PatientName(1).FamilyName` | `""`, **error status** |
| `PIDgrp(1).PID:3.1`, `PATIENT(1).PID:3.1`, `PATIENT_RESULT(1).PATIENT.PID:3.1`, `…PATIENT(1).PID:3.1` | `""`, **error status** |
| the index route, then `seg.GetValueAt("3.1")` | `12345` |

**Both failures set an error status**, which the skills did not say before v1.48.0. So this is silent
only for a caller that discards one — and `GetValueAt`'s status is its **third by-reference argument**,
exactly the one a `<code>` block omits. Pass it and check it.

**Whether a segment is grouped depends on the message type.** `NK1` and `AL1` are *top-level* in an
`ADT_A01`, so `GetSegmentAt("NK1(1)")` there returns the object and `GetValueAt("NK1(1):2.1")` returns
the value. It is `OBX` in an `ORU_R01` — and `NK1` in message types that group it — where the path
fails. Check the structure before concluding the path form is at fault.

**The sub-transform should take a `EnsLib.HL7.Segment`, not the message.** The caller has already
isolated one repeat, so the sub-transform never needs to know which repeat it is; and relative to a
segment there is no index and no group, so numeric paths just work. A sub-transform declared over the
bare segment class has no `sourceDocType`, so symbolic names there yield empty — give it a DocType if
you want names, and otherwise use numbers honestly.

- **Validity.** Verified against IRIS for Health 2026.1 — compiled and run with three repeats.
- **Severity.** High (the zero-iteration form completes successfully and produces nothing).
- **Example.** `examples/ch02_hl7v2/dtl-hl7-repeating-segments.cls`,
  `examples/ch02_hl7v2/dtl-obx-to-text.cls`,
  `examples/ch02_hl7v2/msg-obs-summary.cls`,
  `examples/ch02_hl7v2/tdd-hl7-repeating-segments.cls`

### 3.1 CDA-from-XSD class generation: Persistent + no Relationships + OnDelete Cascade

When importing CDA into ObjectScript classes from the XSD via the XML Schema Wizard, the only working combination is:

- **Persistent** — required so messages persist with Ensemble messages
- **No Relationships** — `Relationships=1` causes serialisation to XML to take ~60 s per CDA (too slow for production)
- **`OnDelete = Cascade`** — required so purging an Ensemble message also purges the CDA child rows (avoids orphan accumulation)

Tested alternatives that fail:

- Serializable classes — cyclic-reference compile error (`Component` contains `Component`).
- Persistent with Relationships — slow XML serialisation as above.

- **Validity.** Still valid.
- **Severity.** High.
- **Example.** `examples/ch03_cda/cda-from-xsd-persistence-pattern.cls`

### 3.2 Comanda/Resposta inheritance trick for "one-of-N subtypes" payloads

When the schema defines one envelope type whose actual content is one of N subclasses (e.g. `Comanda` with `SC1` or `SC2` content variants), make the generated wrapper class abstract and create concrete subclasses (`ComandaSC1`, `ComandaSC2`) that the BS instantiates based on inspection of the inbound payload. The DataTransform Wizard then sees concrete types and proposes correct mappings.

- **Validity.** Still valid.
- **Severity.** Medium.
- **Example.** `examples/ch03_cda/comanda-resposta-inheritance.cls`

### 3.3 CDA stylesheet (`cda.xsl`) security advisory: April 2014+ only

The standard HL7 CDA stylesheet had multiple security holes before April 2014: XSS via the `nonXMLBody` rendered inside an `<iframe>`, illegal table attributes (`onmouseover`), image URIs to hostile sites. Use only the patched version from the HL7 Structured Documents WG.

- **Validity.** Still valid as a sanity check on any CDA viewer shipped with a customer system.
- **Severity.** High (security).

### 3.4 SOAP carrying CDA / HL7 as MessageBody — the canonical pattern

When a third-party WSDL specifies a custom `acceptMessage(message)` with the HL7 ER7 text in a string field (NOT the standard Ensemble `EnsLib.HL7.Util.SOAPClient` shape), customise the auto-generated SOAP proxy:

- Change the parameter from `%String` to `%Stream.GlobalCharacter` (HL7 messages can exceed string limits).
- Copy `EnsLib.HL7.Operation.SOAPOperation` as the BO base.
- Override `..Adapter.WebServiceClientClass` to point to the custom proxy.
- Adapt `..Adapter.InvokeMethod("acceptMessage", ...)` (default would call `Send`).

The same pattern applies for SOAP-carrying-CDA to a regional health-record exchange (e.g. `<publishDocument>` with a CCD `<ClinicalDocument xmlns="urn:hl7-org:v3">` directly in the SOAP Body parameter).

- **Validity.** Still valid.
- **Severity.** High.
- **Example.** `examples/ch03_cda/soap-messagebody-hl7-proxy.cls`

---

## 4. FHIR

### 4.1 FHIR Façade pattern (canonical for mobile-data-into-EMR)

Use IRIS as a FHIR Façade — not a FHIR repository — when the data needs to land in an existing EMR. The Façade keeps FHIR as the public API contract; the actual data is owned by the EMR. Avoids dual-write + reconciliation.

Reference architecture (a hospital site, 2024 — personal device data ingestion):

```
device → vendor mobile app
       → Google Health Connect / Apple HealthKit
       → hospital native mobile app
       → HTTPS+OAuth2 → IRIS-for-Health 2024.1 (FHIR Façade + OAuth2 server)
       → REST/SOAP → SAP (EMR)
```

- **Validity.** Still valid; Façade is a first-class deployment mode.
- **Severity.** Medium.

### 4.2 Mobile clients: OAuth 2.0 with PKCE

For mobile clients, use the OAuth 2.0 `Authorization Code Grant Type with PKCE extension`. Don't use `client_credentials` (machine-to-machine, no user) or implicit (deprecated). PKCE protects the auth code from interception on mobile.

- **Validity.** Still valid.
- **Severity.** High.

### 4.3 Privacy-preserving identity flow on a public FHIR Façade

When the FHIR server is on the public Internet, minimise the data IRIS holds. The EMR generates a per-program patient identifier (UUID, email, opaque ID) and shares it both with IRIS (for OAuth authentication) and with the patient (who keys it into the mobile app). IRIS only ever sees the opaque ID, never PHI from the EMR.

- **Why.** Reduces both attack surface and GDPR scope.
- **Severity.** High.

### 4.4 Wire shape: Bundle of Patient + Observation resources

The data shape sent from mobile → FHIR API: a Bundle of `Patient` (with the per-program identifier) + a collection of `Observation` resources, sent as a single FHIR Bundle.

- **Severity.** Low.

### 4.5 FHIR R4 is the version targeted in 2024+

New customer FHIR work in 2024+ uses HL7-FHIR R4. Earlier customer work in this corpus (2017–2018) was DSTU2/STU3.

- **Validity.** Tag any DSTU2/STU3 finding as **Superseded by FHIR R4**.

### 4.6 FHIR Façade SOW out-of-scope checklist

Every FHIR-Façade SOW must contain an explicit "out-of-scope" list with at least these six items, since most customer escalations come from one being assumed by the wrong party:

1. The TLS server certificate (from a CA — must be requested in advance).
2. Hardware.
3. Maintenance & support phase.
4. The IRIS license (assumes an existing license can absorb the new namespace).
5. The IRIS upgrade if not already on a version that supports the FHIR R4 façade.
6. The EMR-side API (the customer's developer must expose it; IRIS calls it).

- **Severity.** Medium (process).

### 4.7 Operational requirements for a public FHIR Façade

The four canonical things to monitor on a public FHIR Façade:

1. Listing of registered users (program enrolment).
2. Listing of users + the data they sent.
3. Errors in observation reception.
4. OAuth login error log.

- **Severity.** Medium.

### 4.8 FHIR repository as DataLake backbone (2021 trend)

A 2021+ trend: customers replace ETL → DW with HL7v2 → FHIR-repository → consumer-via-FHIR. One customer's project: build a FHIR repository on infrastructure independent of the HIS; replaces FactTable/Cube exports for WebFocus reporting; consumed by Microsoft Dynamics CRM (which speaks FHIR natively).

Open architectural questions captured in that plan (useful as a checklist):

- SMART-on-FHIR layering on top of the repo
- FHIR validation enforcement
- FHIR client patterns inside IRIS for inserts/updates with linked resources (avoid duplicate-Observation insertion)
- Profile + Extension creation, IG Publishing tool
- Versioning support in IRIS
- Anonymisation requirements

- **Validity.** Snapshot 2021; verify current state at audit time.
- **Severity.** Low (planning).

### 4.9 FHIR SQL Builder (IRIS for Health 2022.1+)

The FHIR SQL Builder projects FHIR repository data to custom SQL schemas WITHOUT moving the data. Use cases: ANSI SQL queries / Power BI / Tableau against FHIR data, when data analysts know SQL but not FHIRPath. Components: IRIS for Health FHIR Repository → FHIR SQL Builder analysis engine → custom SQL projection tables → Builder Client UI. Design via match expressions (FHIRPath subset) e.g. `system='http://hospital.smarthealthit.org'` to filter Patient.identifier arrays.

Setup: Docker-based; portal at `/csp/fhirsql/index.csp`. **The setup call is not `Setup(path)`** — read from
the dictionary, `HS.HC.FHIRSQL.Utils.Setup.Setup` takes **three** parameters and returns **void**:

```
Setup(dir="//projects/healthshare/appmodules/HSHC-WIP/HealthConnect.FHIRSQL/latest",
      pNamespace=..#FHIRNAMESPACE,
      pStrategyClass:%String="HS.FHIRServer.Storage.Json.InteractionsStrategy")   -> VOID
LoadFHIRData(ns=..#FHIRNAMESPACE, dir=".../internal/testing/data",
             pSome=0, pPath:%String="", pFileLimit:%Integer="")                   -> VOID
```

`dir`'s default is an InterSystems **build** path, and **`LoadFHIRData` is the method whose `dir` names
data** — so `Setup("/data/fhirdata/")` passes a data directory into a parameter the defaults suggest is not
for data. Both return void, so `Set tSC = ...Setup(...)` raises `<COMMAND>` (§6.21). Class parameters:
`FHIRNAMESPACE = "DEMO"`, `APPNAMESPACE = "HSSYS"`. See §4.13 for the existence test that pins this.

- **Validity.** Verify current GA status; this was 2022.1 EAP.
- **Severity.** Medium.

---

### 4.10 FHIR interop — the Facade wiring, and why it needs a Foundation namespace

**The prerequisite is a namespace, not a class name, and that is why it costs time.** `HS.*` is
not mapped into an ordinary namespace: in `USER`, `HS.FHIRServer.Interop.Operation` does not exist,
so every reference reads as a typo and the reflex is to hunt for the "real" name. There isn't one.
IRIS for Health ships `HSLIB`/`HSSYS`/`HSCUSTOM` in the image; a **Foundation namespace** maps them
in and is interop-enabled at the same time (HXFHIRINS §2.3.1):

```objectscript
 Do ##class(HS.Util.Installer.Foundation).Install("FHIRFOUNDATION")
 Set $namespace = "FHIRFOUNDATION"
 Do ##class(HS.FHIRServer.Installer).InstallNamespace()
 Do ##class(HS.FHIRServer.Installer).InstallInstance(appKey, strategyClass, metadataPackages)
```

A Foundation namespace is a strict **superset** of a plain interop namespace — verified: the whole
example bank and every inline snippet compile in it with byte-identical results. So it is also what
the example gate runs in, and FHIR stops being a special case.

**The three interop classes, none of them guessable:** `HS.FHIRServer.Interop.Service` (inbound),
`HS.FHIRServer.Interop.Operation` (outbound to a **local** FHIR server), and
`HS.FHIRServer.Interop.HTTPOperation` (outbound to an **external** one). The body travelling between
them is `HS.FHIRServer.Interop.Request`/`.Response` — not a project message class and not a raw
stream, so a DTL over a FHIR payload works on the Request's `QuickStreamId`, not on properties.

**Facade vs Repository is one ClassName.** `HTTPOperation` means the resources live in the external
server and nothing persists locally; `Interop.Operation` means this namespace serves from its own
storage. Same wiring either way.

- **Source.** Verified against IRIS for Health Community 2026.1 in a Foundation namespace, 2026-09-18.
- **Validity.** Still valid.
- **Severity.** High — the namespace prerequisite is invisible until nothing resolves.
- **Example.** `examples/ch04_fhir/production-fhir-facade.cls`

### 4.13 An existence test must read the dictionary — a call-through to a missing method compiles clean

A version-dependent platform API needs a standing check, and the obvious way to write one does not work.

**A call never proves existence.** Measured five ways:

| construct | result |
|---|---|
| `##class(HS.Totally.Absent).DoesNotExist()` | **compiles clean** |
| `##class(HS.FHIRServer.Service).NoSuchMethodAnywhere()` | **compiles clean** |
| `Property P As HS.Totally.Absent;` | `#5373 … used by 'X:property:P'` |
| `ClassMethod Go(pArg As HS.Totally.Absent)` | `#5373 … used by 'X:Go:FormalSpec'` |
| `Class X Extends HS.Totally.Absent` | `#5373 … used by 'X:superclass'` |

`#5373` is raised **only** by a class in a **type** position — property, formal spec, superclass. A method
call never raises it. So "does this API exist?" written as a call-through asserts nothing, which is §6.20's
point about arity applied to existence. Read `%Dictionary.CompiledClass` / `%Dictionary.CompiledMethod`
instead.

**A correction to this project's own reasoning.** The coverage-map row said tier 2 "excuses `#5373` as a
placeholder dependency". It does not — tier 2 ends `ok = not failed`, so any failure including `#5373`
fails it. The excuse lives in **tier 3**, the skill-snippet tier, where an illustrative
`MyApp.Msg.SomeRequest` is legitimate. The conclusion survives for the stronger reason above.

**The surface this pins**, all read from the dictionary — and two facts contradict what §4.9 said:

| member | signature | returns |
|---|---|---|
| `Setup` | `(dir="…/HSHC-WIP/HealthConnect.FHIRSQL/latest", pNamespace=..#FHIRNAMESPACE, pStrategyClass:%String="HS.FHIRServer.Storage.Json.InteractionsStrategy")` | **void** |
| `LoadFHIRData` | `(ns=..#FHIRNAMESPACE, dir="…/internal/testing/data", pSome=0, pPath:%String="", pFileLimit:%Integer="")` | **void** |
| `Install` | `(pNamespace="HSSYS")` | — |

So `Setup` takes **three** parameters, not one; `dir`'s default is a **build** path while `LoadFHIRData`'s
is a data path; and both return **void**, so assigning either raises `<COMMAND>` (§6.21). `HS.HC.FHIRSQL.Utils.Setup`
is present in the interop namespace **and** in `HSLIB`; class parameters are `FHIRNAMESPACE = "DEMO"` and
`APPNAMESPACE = "HSSYS"`.

**Counting declared parameters needs two guards**, and they are easy to ship untested. A comma can sit
inside a parenthesised type-parameter list (`%String(MAXLEN=10,TRUNCATE=1)`) or inside a quoted default
(`="a,b"`), so a naive `$Length(spec, ",")` over-counts. Mutation-checking caught this: neither guard was
exercised by any real FHIR SQL spec, and the first attempt at a test put every comma inside quotes, which
exercised only one of the two.

- **Not executed, and stated as such.** Neither `Setup` nor `LoadFHIRData` was called: FHIR SQL Builder is
  not installed here, so what `Setup` does with a data path is read from its defaults, not observed.
- **Source.** Verified against IRIS for Health Community 2026.1, 2026-09-19: five compile probes for
  `#5373`, and every signature and class parameter read from `%Dictionary`.
- **Validity.** Still valid.
- **Severity.** High — a call-through existence test passes whether the API is there or not.
- **Example.** `examples/ch04_fhir/fhirsql-setup-existence-test.cls`,
  `examples/ch04_fhir/tdd-fhirsql-setup-existence.cls`

### 4.12 `Bundle.type` decides whether all-or-nothing applies, and `batch` satisfies the prose while breaking the guarantee

`skills/fhir` said "Send the Bundle as a transaction so all-or-nothing semantics apply server-side" and
said nothing about `batch`. The sentence is true and insufficient: a `batch` Bundle satisfies every part of
it a reader would check, and gets none of the atomicity.

**The two are indistinguishable except by `type`.** Measured with `%DynamicObject`, no server involved:

```
{"resourceType":"Bundle","type":"batch","entry":[...]}
    resourceType = Bundle      entry.%Size() = 1
```

Same `resourceType`, same `entry` array, same resources. "Is it a Bundle?" and "does it have entries?" both
pass.

**What the difference actually is**, read from the shipped `HS.FHIRServer.DefaultBundleProcessor` on this
instance:

| method | what it contains |
|---|---|
| `ProcessBundle` | `If (tBundleType="transaction") { Set isTransaction = 1 }` … `} elseif (tBundleType="batch") {` |
| `ProcessBundle` | `If (tBundleType="transaction") \|\| (tBundleType="batch") {` — the only two accepted |
| `ProcessBundle` | `$$$ThrowFHIR($$$HSFHIRErrInvalidBundleTypeForTransaction, tBundleType, $$$OutcomeIs(400, "error", "invalid"))` |
| `ExecuteBundleMain` | `// For transaction, if an interaction fails then quit, perform TROLLBACK,` |
| `ExecuteBundleMain` | `if (pBundleType = "transaction") { … }` — and **no** `pBundleType = "batch"` equivalent |

Three consequences, all of which reach the caller:

1. **Only `transaction` and `batch` reach the processor.** `collection`, `document`, `message`,
   `searchset`, `history`, `transaction-response` are rejected with an OperationOutcome and **HTTP 400**.
   That failure is loud and fine.
2. **`isTransaction` is 1 only for `transaction`.** `batch` is accepted with it 0.
3. **The rollback is guarded by that flag.** A failed entry in a `batch` leaves the entries that already
   succeeded in place. The response is `200` with a `batch-response` carrying per-entry statuses — so a
   caller that checks the outer HTTP status concludes the whole Bundle was applied.

**So validate `Bundle.type` before sending, and stop there.** The guard's job is one comparison. Do **not**
re-implement transaction semantics in your own code: the server has them, and a second implementation is a
second thing to get wrong and to keep in step.

Distinguish the three refusals, because they need different fixes: `batch` (accepted, not atomic), a
missing `type` (400), and any other value (400). A single "invalid Bundle" message sends the reader to the
wrong place.

- **Not measured behaviourally, and stated as such.** No FHIR endpoint is configured in the gate namespace
  (`HS_FHIRServer.ServiceConfigData` does not exist there — SQLCODE −30), so a failing `transaction` was
  never posted and rolled back here. The table above is **read from the shipped implementation**, not
  executed. `tdd-fhir-bundle-transaction-guard.cls` asserts that implementation text, so an IRIS upgrade
  that changes the branching fails a test rather than quietly invalidating this section.
- **Source.** Verified against IRIS for Health Community 2026.1, 2026-09-19: `%DynamicObject` parsing of
  both Bundle shapes; `HS.FHIRServer.DefaultBundleProcessor.ProcessBundle` and `.ExecuteBundleMain`
  implementations read from `%Dictionary.CompiledMethod`; the guard run against seven type values.
- **Validity.** Still valid.
- **Severity.** High — the wrong type is accepted silently and leaves partial data.
- **Example.** `examples/ch04_fhir/fhir-bundle-transaction-guard.cls`,
  `examples/ch04_fhir/tdd-fhir-bundle-transaction-guard.cls`

### 4.11 The FHIR payload is a stream id, and every way of touching it fails quietly

§4.10 ends on one clause — "a DTL over a FHIR payload works on the Request's `QuickStreamId`, not on
properties". That clause is correct and it is not enough, because *acting* on it runs into four
separate silent failures. All of the following is measured against IRIS for Health Community 2026.1.

**1. There is no payload property, so there is nothing for `<assign>` to map.** The whole public
surface of the message is four properties:

| property | type | |
|---|---|---|
| `QuickStreamId` | `%String` | the payload, by reference |
| `Request` | `HS.FHIRServer.API.Data.Request` | serial: `RequestMethod`, `RequestPath`, `Type`, `Interaction`, `Id`, `QueryString`, `Prefer`, … |
| `HSCoreVersion`, `HSMinVersion` | `%String` | inherited bookkeeping from `HS.Util.EnsRequest` |

A DTL can therefore route and rewrite **metadata** with `<assign>`, and can do nothing to the body
without a `<code>` block that opens the stream by id.

**2. `<assign>`ing the id is a reference copy, not a payload copy.** `QuickStreamId` is a `%String`,
so `<assign value='source.QuickStreamId' property='target.QuickStreamId'/>` compiles, runs, returns
`$$$OK`, and yields two message headers over **one** body. Measured: two saved
`HS.FHIRServer.Interop.Request` rows (41 and 42) with the same id, one stream. For read-only
fan-out that is fine and cheap. It is not a transform, and the Visual Trace will show the same
payload on both hops whichever one you later modify.

**3. Nothing deletes the stream, and `%ExistsId` cannot tell you whether it is there.** Deleting the
message leaves the payload behind — measured, `$D(^HS.Stream("18"))` is `11` before **and** after
`%DeleteId`, and the stream still opens and reads. There is no `%OnDelete` anywhere on
`HS.FHIRServer.Interop.Request` → `HS.Util.EnsRequest` → `Ens.Request` → `Ens.MessageBody`, so a
message purge does not reclaim `^HS.Stream`; budget for it the way §1.16 budgets for orphaned SDS
streams.

The guard the reflex reaches for does not work either:

```objectscript
 // WRONG -- this rejects every payload that has ever existed.
 If '##class(HS.SDA3.QuickStream).%ExistsId(tRequest.QuickStreamId) { Quit $$$ERROR(...) }
```

`%ExistsId` returns **0 for a stream that plainly exists**. Positive control, on a freshly created
stream nobody had deleted: `%ExistsId` = 0, `%OpenId` returns an object, the full body reads back,
`$D(^HS.Stream("16"))` = 11. The reason is structural rather than a bug to wait out —
`%Dictionary.CompiledStorage` has **zero rows** for `HS.SDA3.QuickStream` and `HS_SDA3.QuickStream`
is not a table (`SQLCODE -30`). The class keeps its data in `^HS.Stream` and has no SQL extent for
existence to be looked up in. **Test `$IsObject(%OpenId(...))`, never `%ExistsId`.**

**4. Writing the outgoing stream is where the payload is actually lost.** Three traps, in the order
you meet them:

- **`%New()` gives you a *temporary* stream.** The signature is `%OnNew(pID="", pTemp=1)` — the
  default is temp, and the data goes to `^CacheTemp.HS.Stream` with an id like `T7`. Anything that
  will be read by another process, or after a restart, needs `%New("", 0)`.
- **`%Save()` does not write the buffer.** Measured: after `Write("ORIGINAL")` and `%Save()` — both
  returning `$$$OK` — `^HS.Stream(8)` is *empty*. `Flush()` writes it; so does letting the OREF go
  out of scope, which is `%OnClose` doing the flush you did not ask for. A reader that opens the id
  before either happens gets `Size` 0 and reads `""`, with no error anywhere. Past
  `BUFFERLEN` (32000) it is worse: the overflow chunks were auto-flushed, so the reader gets a
  **partial** body, which reads as a truncation bug rather than a missing flush.
- **`Clear()` destroys the object.** It is the obvious way to rewrite a payload in place, and it
  empties `GRef` **and** `Id`; the following `Write()` still returns `$$$OK`, and `Flush()` throws
  `<SYNTAX>Flush+4^HS.SDA3.QuickStream.1` — a `<SYNTAX>` from inside deployed platform code, not a
  `%Status` you can check. Catching it is not enough: the broken object throws **again** when it is
  destroyed, after your method has already returned its value, so the caller gets `SQLCODE -400`
  from a frame that looks fine. Measured both ways — releasing the object inside its own `Try`
  ("RELEASE THREW `<SYNTAX>`") is what makes the caller see a clean return.

So: **do not rewrite a QuickStream; build a new one.** `CopyFromAndSave(source)` is the paired
method that persists in one step, and it writes the size node (`^HS.Stream(id,0)`) that
`Write`+`Flush` leaves out:

```objectscript
 Set tIn = ##class(HS.SDA3.QuickStream).%OpenId(pRequest.QuickStreamId)
 If '$IsObject(tIn) { Quit $$$ERROR($$$GeneralError, "payload stream is gone") }
 Do tIn.Rewind()
 Set tBody = ""
 While 'tIn.AtEnd { Set tBody = tBody _ tIn.Read(32000) }   // Read defaults to 32000, not "all"

 Set tTmp = ##class(%Stream.GlobalCharacter).%New()
 Do tTmp.Write(<the edited body>)
 Set tOut = ##class(HS.SDA3.QuickStream).%New("", 0)        // 0 = NOT temporary
 Set tSC  = tOut.CopyFromAndSave(tTmp)
 Set tTarget.QuickStreamId = tOut.Id                        // a NEW id, so the inbound survives
```

Measured end to end: inbound `…"family":"DOE"…` unchanged, outbound `…"family":"REDACTED"…`,
different ids.

- **Source.** Verified against IRIS for Health Community 2026.1 in a Foundation namespace,
  2026-09-18, every claim above by probe rather than by document.
- **Validity.** Still valid.
- **Severity.** High — four independent paths here return `$$$OK` while losing or sharing the payload.
- **Example.** `examples/ch04_fhir/dtl-fhir-redact-quickstream.cls`,
  `examples/ch04_fhir/bp-fhir-request-quickstream.cls`,
  `examples/ch04_fhir/tdd-fhir-quickstream-payload.cls`

## 5. BPL & DTL patterns

### 5.1 BS that exposes a SOAP service: how to wire it

When you need a Business Service that accepts inbound SOAP requests:

1. New → General → Web Service in Studio; define the WS.
2. Change the parent class from default `%SOAP.WebService` to `EnsLib.SOAP.Service`.
3. Refactor → Override the `Adapter` parameter to blank (default would be `EnsLib.SOAP.InboundAdapter`, which prevents direct inbound).
4. Implement web methods with `[WebMethod]` and parameters typed to `MSG.<Name>{Req|Rsp}` classes.
5. Override `OnProcessInput` and call the BP synchronously or asynchronously as needed.

- **Validity.** Still valid.
- **Severity.** Medium.
- **Example.** `examples/ch05_bpl_dtl/soap-business-service.cls`

### 5.2 BS that runs on a schedule: use a custom adapter for wall-clock triggers

Default Ensemble inbound adapters only do interval scheduling ("every X seconds"). For wall-clock schedules (daily 08:30, weekdays 08–18, etc.) use a custom adapter (e.g. `Demo.ADP.SchedulerAdapter`) with a cron-style format `min hour day month dayOfWeek`. Or (modern alternative) use IRIS's native task framework: subclass `%SYS.Task.Definition` and override `OnTask`. (`%SYS.TaskSuper` also exists but is documented “for internal use only” — it is the persistent superclass of `%SYS.Task` and has no `OnTask`.)

- **Validity.** Still valid; prefer native task framework for greenfield.
- **Severity.** Low.

### 5.3 XML projection of message classes — three settings to know

**`XMLIGNORENULL = 1`** (class-level, NOT property-level). Forces empty-string properties to appear in the XML output as empty elements (`<NOM/>`). **Caveat:** for `list of <T>` collections where every item is empty, the list element is omitted entirely — there is no clean way to force its presence except manual XML manipulation.

**`CONTENT = "STRING"` vs `CONTENT = "ESCAPE"`** on `%Stream.GlobalCharacter` properties. `STRING` wraps the content in `<![CDATA[...]]>`. `ESCAPE` XML-escapes the text. Pick `STRING` when the payload is XML you don't want re-escaped (e.g. the CDA going through a SOAP envelope); pick `ESCAPE` for free-text fields.

**`OUTPUTTYPEATTRIBUTE = 0`** on the SOAP proxy class — suppresses `xsi:type` attributes on every element. Some SOAP servers reject the unexpected attributes (see §6).

- **Validity.** Still valid (verify in IRIS 2024.x — long-standing quirks).
- **Severity.** Medium.
- **Example.** `examples/ch05_bpl_dtl/xml-projection-settings.cls`

### 5.4 ObjectScript error-handling idiom

```objectscript
{
    #DIM tSC as %Status = $$$OK
    #DIM errObj as %Exception.AbstractException
    try {
        $$$THROWONERROR(tSC, ..<MethodName>(<args>))
        // OR
        set tSC = ..<MethodName>(<args>)
        $$$ThrowOnError(tSC)
    } catch (errObj) {
        set tSC = errObj.AsStatus()
    }
    quit tSC
}
```

- **Why.** Ensemble libraries and wizard-generated code don't use modern try/catch; refactor opportunistically. Always return `%Status`.
- **Validity.** Still valid.
- **Severity.** Low (style).
- **Example.** `examples/ch05_bpl_dtl/objectscript-trycatch.cls`

### 5.5 Async logging: prefer `^IRISTemp.*` + `%SYSTEM.Semaphore` over IPQ

When implementing async logging from many writer processes to one (or a few) logger reader process(es), choose **temporary globals** (under `^IRISTemp.*`) over IRIS IPQ. The logger blocks on a semaphore and is woken by writers when data is added. Multiple readers possible; sync via the same semaphore.

**Get the semaphore class right.** It is `%SYSTEM.Semaphore` — singular, `%`-prefixed — reached as `$SYSTEM.Semaphore`. There is no `System.Semaphores`. It is an *instance* API, not class methods on `$SYSTEM`; there is no `Signal` and no `Wait`:

```objectscript
set sem = ##class(%SYSTEM.Semaphore).%New()
do sem.Create(name, 0)      // owner creates; joiners use sem.Open(name)
do sem.Increment(1)         // writer signals
set rc = sem.Decrement(1, timeout)  // logger waits
```

Instance methods: `Create(name,value)`, `Open(name)`, `Delete()`, `Increment(value)`, `Decrement(amount,timeout)`, `GetValue()`, `SetValue(amount)`, `AddToWaitMany()`, `RmFromWaitMany()`, `WaitCompleted()`. Class method: `WaitMany(timeout)`.

Why temporary globals over IPQ:

- IPQ is one-writer-one-reader per queue — many-writers-one-reader needs the internal undocumented `%SYSTEM.IPQSet`.
- IPQ has bounded size — full queue blocks writers, cascading pause across the application.
- IPQ is memory-only (lost on crash).

Temporary globals are not journalled, never part of the writer's transaction (no rollback risk), and only spill to disk on memory overflow — graceful degradation. IPQ's pass-by-reference benefit (`IPQ.MsgReceivedByRef()`) only matters for very-large objects; for typical log records (< 1 MB) it's dwarfed by the blocking risk.

- **Validity.** Still valid.
- **Severity.** Medium.
- **Example.** `examples/ch05_bpl_dtl/async-logger-iristemp-semaphore.cls`

---

### 5.6 Custom BPL: context variables, a sync call, and the code-block idiom

Reach for a custom BPL only when the flow is genuinely multi-step: synchronous sub-calls, conditional branches, fan-out/aggregation, error compensation. For "route this message onwards", use a MessageRouter plus a routing rule (§5.8) — a hand-written `Ens.BusinessProcess.OnRequest` doing the routing is conformance **CR-1**.

The `<context>` block is the point of the shape. Context properties persist for the BPL's whole lifetime and survive a `<call>`; locals inside a `<code>` activity do not. Anything that must cross an async boundary lives in the context.

Two traps that are not visible in the editor:

- The BPL editor writes **straight into the namespace** and bypasses the source-of-truth gate. On some IRIS versions it silently strips `XData BPL` on first open, and the class then reports `Missing BPL Data`. Recovery is a copy-paste back into the block — which only works if the class is on disk as text. After any editor session, `iris_doc(mode=get)` the class and write it back to `src/`.
- A BO's `Response Timeout` must be **smaller** than the calling BP's. Whichever side times out first owns the error context; if the BP goes first, the BO never gets to record its own failure.

- **Validity.** Still valid.
- **Severity.** Medium.
- **Example.** `examples/ch05_bpl_dtl/bpl-order-process.cls`

---

### 5.7 DTL: declare the transform, don't write it imperatively

An `Ens.DataTransformDTL` subclass with **no `XData DTL` still compiles** — and the Portal's DTL editor then opens nothing (conformance **CR-4**). Moving the same logic into a hand-written BP `OnRequest` is **CR-1**, a P1 finding. If a transform genuinely cannot be declared, that is a design signal worth raising, not a licence to write it by hand.

**The same rule holds inside the XData: declarative first (#437).** `<assign value=…>` takes any ObjectScript expression, `$select` included, so a `<code>` block that sets one property is an `<assign>` written the long way. Keep `<code>` for logic no action can declare, such as a query or date arithmetic. The example below used to build `Note` in a `<code>` block. It is one `<assign>` now, and the old `<code>` version and the new one give identical results on the suite in `tdd-testproduction-dtl.cls`. That suite gained the assertion on the second `$select` branch, and a mutant that always appends ` pid=` fails it.

**The body is XML first and ObjectScript second.** The operators that collide are the ones ObjectScript uses most:

| ObjectScript | Inside XData |
|---|---|
| `&&` | `&amp;&amp;` |
| `&` | `&amp;` |
| `<`, `<=` | `&lt;`, `&lt;=` |

An unescaped `&` fails with `ERROR #6301: SAX XML Parser Error: expected entity name for reference`, and the reported line and offset point into the **XData stream**, not into your source file — the numbers will not match your editor. Wrapping raw ObjectScript in `<![CDATA[ … ]]>` avoids the whole class of problem and survives later edits better.

**Compile order matters.** `Transform` is built by a method generator that resolves `sourceClass` and `targetClass` at generation time, so both must already be compiled. Compiling a DTL in the same batch as its own message classes can fail with `#5001 <CLASS DOES NOT EXIST>` wrapped in `#5490 Error running generator`, even though the classes are in the batch. It is an ordering artefact, not a defect — compile the messages first, or just compile twice.

- **Validity.** Still valid.
- **Severity.** High.
- **Example.** `examples/ch05_bpl_dtl/dtl-order-to-vendor.cls` (+ sibling `msg-vendororder.cls`)

---

### 5.8 Routing rule: one rule per source msgClass, N sends inside it

The canonical fan-out is **one `<rule>` per source message class, with N `<send>` actions inside its `<when>` block** — not one rule per destination. Splitting per destination to "isolate failures" conflates runtime fault tolerance with architecture: it multiplies rules and makes routing harder to reason about. Flaky destinations are handled by settings on the Router **item** — `AlertOnError`, `BadMessageHandler`, `ReplyCodeActions`.

**Pair the engine with the assist class.** A rule for custom `Ens.Request` subclasses uses `EnsLib.MsgRouter.RuleAssist` with `context="EnsLib.MsgRouter.RoutingEngine"`. HL7 needs `EnsLib.HL7.MsgRouter.RuleAssist` and `EnsLib.HL7.MsgRouter.RoutingEngine`; running HL7 through the generic engine still compiles and still passes tests, but silently loses schema validation and the `{MSH:9.1}` paths (conformance **CR-6**).

**A `condition=` is not ObjectScript.** The rule XData is compiled into `evaluateRuleDefinition` by a generator that reports offsets into *generated* code, so `#5490` never points at what you wrote:

| Don't write | Write |
|---|---|
| `'=` (ObjectScript "not equal") | `!=` |
| `document.Field` | `Document.Field` — capitalised; lowercase does not resolve |
| `##class(Pkg.UTL.X).Check(Document)=1` | put the method on an `Ens.Rule.FunctionSet` subclass, call it bare: `Check(Document)=1` |

**A rule that compiles can still break at runtime.** Nothing checks that `transform=` and `target=` resolve: a missing transform class or a target that is not a production item compiles clean and fails at runtime with `<CLASS DOES NOT EXIST>` or `target 'X' not an item`. Run the pre-flight `ValidateProduction()` validator (in the `bpl` skill) before every production start.

- **Validity.** Still valid.
- **Severity.** High.
- **Example.** `examples/ch05_bpl_dtl/routing-rule-fanout.cls`

---

### 5.9 TDD for interop — `%UnitTest.TestProduction`, and what a green actually proves

Test classes extend **`%UnitTest.TestProduction`**, not `%UnitTest.TestCase`. It is the Interop
superclass: it carries the production lifecycle helpers (`..SendRequest`, `..GetEventLog`) a
routing-rule or BO test needs, and `Run()` works by class name with no `/noload` gymnastics.

**`Parameter PRODUCTION` is compile-time mandatory** — omit it, or set it to `""`, and the class
does not compile. When the production is managed outside the test, declare it anyway and neutralise
the lifecycle with a `TestControl()` that returns `$$$OK`.

**A green only means what the assertions can fail on.** Asserting the `%Status` of a
`Transform()` and nothing else passes against a transform that produced an empty target — the most
common vacuous green there is. Assert on a field the component actually **writes**, and cover both
sides of every conditional.

Run it with the tool, one compiled class per call — `pattern` does **not** expand a package:

```
iris_test(pattern="Example.Tests.OrderToVendor", namespace="<NS>")
```

A suite of N test classes is N calls, all after the last recompile. What is forbidden is mixing
generations, not adding up calls. And `^UnitTestRoot` must point at a directory that exists on the
**server**, or the run reports zero tests and still exits clean.

- **Source.** Workshop cohort 2026-09; verified against 2026.1.
- **Validity.** Still valid.
- **Severity.** High — a vacuous green is worse than a red, because it stops the search.
- **Example.** `examples/ch05_bpl_dtl/tdd-testproduction-dtl.cls`

**A green says nothing about the namespace it ran in.** A real run made 21 tool calls with the schema's
**default** namespace, reported **8 of 8 tests green**, and left nothing at all in the namespace the work
was meant for. Every assertion passed because the classes had been compiled into the default namespace
too. The tests were right about the code and wrong about the place.

**The obvious guard does not work.** "Is this namespace Interoperability-enabled?" is the natural check and
it is useless: measured on IRIS for Health Community 2026.1, `USER` carries `Ens.Director`,
`Ens.Production` **and** `Ens.Config.Item` exactly as an interop namespace does. A run in `USER` passes
that test.

**So assert against the default instead.** No interop project runs its production tests in `USER` — `USER`
is what you get when nobody passed a namespace. It exists on every instance, so the check is portable:

```objectscript
Parameter FORBIDDENNAMESPACE As STRING = "USER";
Parameter EXPECTEDNAMESPACE As STRING = "";

Method TestAaNamespaceIsNotTheInstanceDefault()
{
    Do $$$AssertNotEquals($Namespace, ..#FORBIDDENNAMESPACE, "running in '" _ $Namespace _ "'")
    If ..#EXPECTEDNAMESPACE '= "" {
        Do $$$AssertEquals($Namespace, ..#EXPECTEDNAMESPACE, "and it must be the declared namespace")
    }
    Do $$$AssertTrue(##class(%SYS.Namespace).Exists(..#FORBIDDENNAMESPACE), "POSITIVE CONTROL: that namespace is real, so the assertion compares against something")
}
```

Measured, the same suite compiled and run in two namespaces:

| namespace | verdict |
|---|---|
| the interop namespace | 4 methods, **0 failed** |
| `USER` | 4 methods, **1 failed** — the guard, and only the guard |

The other three methods **passed in `USER`**. Name the guard to sort **first**: a red after eight greens
gets read as a flake.

**Honest limits.** This cannot pin a tool-call parameter, and it cannot catch a wrong-but-*plausible*
namespace — it catches the **default**, which is the mistake that actually happens. A project that knows
its namespace sets `EXPECTEDNAMESPACE` and gets equality. And the positive control matters: assert the
forbidden namespace **exists**, or a pass could mean the name was meaningless.

### 5.10 Message class design — `%Persistent` must be leftmost, and no compile will tell you it is not

An interop message class needs `%Persistent` **as its leftmost superclass** to get its own storage
extent. `Ens.Request` already inherits persistence, so every spelling below compiles, projects to
SQL, saves, and reads its properties back correctly. Only where the rows LAND differs — measured on
IRIS for Health 2026.1 by reading `%Dictionary.CompiledStorage.DataLocation`:

| declaration | `DataLocation` | |
|---|---|---|
| `Extends (%Persistent, Ens.Request)` | `^MyApp.MSG.NameD` | own extent ✅ |
| `Extends (Ens.Request, %Persistent)` | `^Ens.MessageBodyD` | shared — **`%Persistent` present but not leftmost is the same as omitting it** |
| `Extends Ens.Request` | `^Ens.MessageBodyD` | shared |

IRIS takes the **leftmost** superclass as primary, and the primary superclass is what drives
storage. The middle row is the trap: it looks like the rule was followed.

**Why a shared extent costs you.** Every message body in the namespace lands in one global, so
per-message-type purging, a selective index, a `SELECT` over one message type, and any per-type
storage tuning all stop being available — and you discover this at the point where you have a
production-sized global and the least freedom to change it. The defect is invisible in development:
with a hundred test messages nothing about a shared extent looks wrong.

**No tier of the gate can catch this**, which is why it is stated here and asserted in a test. It is
not a syntax error, not a runtime error, and not a wrong result — it is a storage decision that a
compiler has no opinion about. The test reads `DataLocation` out of the dictionary and asserts the
global name; that is the only mechanical check that exists.

- **Source.** Bank audit 2026-09-18; all four interop message classes in this bank had the shared shape.
- **Validity.** Verified against IRIS for Health 2026.1.
- **Severity.** High — silent, and expensive exactly when it is discovered.
- **Example.** `examples/ch05_bpl_dtl/msg-persistent-leftmost.cls`

### 5.11 A `%Persistent` child needs a delete cascade, and the obvious cascade discards its own error

A `%SerialObject` sub-object serialises **inline** into its parent's row: purging the message purges
it too, and there is nothing to cascade. A `%Persistent` sub-object gets **its own rows**, and
`Ens.Util.Tasks.Purge` knows nothing about them — it deletes `Ens.MessageHeader` and the message
row, the child rows stay, and there is no error, no warning and nothing in the Event Log. You find
out when that table is the largest object in the namespace.

The cascade goes on the class that **references** the child. Four things in it, all of which have
shipped wrong here:

| | |
|---|---|
| `{Address}`, not `{ID}` | inside a trigger `{ID}` is the row being deleted — the carrier's own id. `%DeleteId({ID})` deletes whichever child happens to share it: an unrelated row, or none. Silent, because deleting nothing raises nothing. |
| the child must really be `%Persistent` | measured on 2026.1, `%DeleteId` **does** exist on `%SerialObject`, so pointing a cascade at one compiles — and returns `ERROR #5753: Cannot instantiate abstract class` at runtime. |
| capture the `%Status` | `Do ##class(…).%DeleteId(…)` **discards** it. With the row above, that is the entire silent failure: the call fails, the status is dropped, the trigger reports success. |
| guard the empty reference | the property is optional and `%DeleteId("")` errors, so an unguarded trigger sets `%ok = 0` and makes childless carriers **undeletable** — the trigger meant to help a purge is what stops it. |

`Set %ok = 0` aborts the parent delete, so a purge that cannot clean a child stops rather than
orphaning it. The alternative is to log and let the delete proceed. Choose deliberately; what is
never right is discarding the status, which gives you both an orphan and no record.

- **Source.** Bank audit 2026-09-18; the inline snippet this replaces aimed its cascade at a serial class.
- **Validity.** Verified against IRIS for Health 2026.1, and executed: `childBefore=1 delParent=OK childAfter=0`.
- **Severity.** High — silent, and unbounded.
- **Example.** `examples/ch05_bpl_dtl/msg-persistent-child-delete-cascade.cls`

### 5.12 Class-based `Ens.BusinessProcess` — the async reply is silently discarded unless you ask for it

`bpl` recommends a class-based BP when a BPL diagram stops being readable, and CR-1 is a rule about
the shape — but only `Ens.BusinessProcessBPL` was ever shown, so "BP" and "BPL" became synonyms.

Everything turns on the **third positional argument** of `SendRequestAsync`:

```
..SendRequestAsync(target, request, pResponseRequired, pCompletionKey, pDescription)
```

Measured by running both versions in a real production on 2026.1 and counting callbacks:

| `pResponseRequired` | `OnRequest` | operation ran | `OnResponse` | `OnComplete` |
|---|---|---|---|---|
| `1` (correct) | 1 | 1 | **1** | 1 |
| `0` (the defect) | 1 | **1** | **0** | 1 |

Read the `0` row carefully, because the intuition about it is wrong: the operation **did** run and
**did** produce a response. Nothing failed. The reply was simply never routed back, so `OnResponse`
never executes and the process completes **successfully**. The Visual Trace shows a completed BP with
a response from the operation — what it cannot show is that your handling of that response never ran.

The default is `1`, so the defect takes writing `0`, which people do when they mean "I don't need to
block here". That is not what it controls. Async versus blocking is `SendRequestAsync` versus
`SendRequestSync`; `pResponseRequired` is *"will a reply come back to me at all"*.

**Completion is not what returning `$$$OK` does.** While replies are outstanding the framework tracks
them in `..%MasterPendingResponses` and completes only after the last one is handled — then
`OnComplete` runs, and its `response` is what the caller receives. With `pResponseRequired = 0` there
is nothing to wait for, so completion is immediate, which is precisely why the defect presents as a
fast, healthy process.

The callback signatures are not guessable, and `callresponse` (the target's reply) versus `response`
(what this process returns) is easy to get backwards:

```
OnRequest(request, *response)
OnResponse(request, &response, callrequest, callresponse, pCompletionKey)
OnComplete(request, &response)
OnError(request, &response, callrequest, pErrorStatus, pCompletionKey)
```

`pCompletionKey` is how replies are told apart: with more than one outstanding call `OnResponse` is
entered once per reply and the key is the only discriminator.

**AND THE OTHER HALF: not overriding `OnResponse` at all.** Everything above is about the reply never
arriving. The opposite mistake is leaving `pResponseRequired` at its default `1` — so the reply *does*
arrive — and never overriding the callback. Read at the source, `Ens.BusinessProcess.OnResponse` is:

```objectscript
// Subclass responsibility
Quit $$$EnsError($$$NotImplemented)
```

and `$$$NotImplemented` renders as `ERROR #5003: Not implemented`. So **every** reply terminates the
process:

```
<Ens>ErrBPTerminated: Terminating BP BP.Whatever # due to error: ERROR #5003: Not implemented
```

The two halves are the same omission with opposite symptoms, and neither shows up where you look:

| | `OnResponse` runs? | process | where the evidence is |
|---|---|---|---|
| `pResponseRequired = 0` | **no** | completes **green** | nowhere — Visual Trace shows success |
| default `1`, no override | invoked, unimplemented | **terminated**, once per reply | Event Log only |

The second is worse to diagnose than it sounds, because **the circuit can still deliver**: the outbound
operation already ran before the reply came back, so rows land in the target table, an end-to-end test
passes, and the failure exists only as `ErrBPTerminated` entries in the Event Log — which is exactly where
nobody looks once the data has arrived.

`Ens.BusinessProcessBPL` is exempt: it **generates** its own `OnResponse` (the body opens
`If %compiledclass.Name="Ens.BusinessProcessBPL" Quit $$$OK`, then generated code). This is the whole
reason "BP" and "BPL" being treated as synonyms is expensive — the obligation exists only for the hand
form. `EnsLib.MsgRouter.RoutingEngine` has nothing to implement either, which is the other way out.

**This is now an ENFORCED criterion.** `CR-15` fires mechanically on a hand `Ens.BusinessProcess`
that calls `SendRequestAsync` and overrides no `OnResponse`. It complements `CR-1` rather than
repeating it: CR-1 has legitimate exceptions, and when a hand BP is written *with* reason, CR-15 is
the obligation that comes with it.

Two layers, deliberately at different thresholds:

| layer | when | fires on |
|---|---|---|
| `conformance_prescan.py` (PostToolUse) | the class is written | advisory — any hand BP with no `OnResponse` whose `pResponseRequired` this file cannot rule out |
| `conformance_stop_gate.py` (Stop) | work is declared done | **blocks** — only where at least one call site provably leaves `pResponseRequired` at `1` |

The split is the whole design. It went to the Stop gate because an advisory was measured being read,
acknowledged and stepped over (#331: two flagged classes shipped, and the resulting production logged
16 `ErrBPTerminated`) — an advisory competes with sixty steps of context, a check at the end does not.
`CR-15` and not `CR-1` is what got escalated, because CR-1 has exceptions and blocking correct work at
the end of a long session is worse than an ignored warning.

**And `pResponseRequired = 0` is an EXEMPTION from the block, not a defect of it.** Re-measured
2026-09-19, three hand BPs in one production, one message each:

| `pResponseRequired` | `OnResponse` | Event Log | reached the operation |
|---|---|---|---|
| default (`1`) | absent | `ERROR #5003` / `<Ens>ErrBPTerminated` | yes |
| explicit `0` | absent | clean | yes |
| default (`1`) | present | clean | yes |

Row 2 is why the enforcing layer reads `pResponseRequired` **per call site** instead of matching text.
A fire-and-forget call never invokes the callback and cannot fail this way, so a class making only
those calls is correct without `OnResponse` — and the file-level escape a text match would need ("a
`0` appears in a `SendRequestAsync` call") is satisfied by one such call in a class that *also* makes
a default one, which is a real defect waved through. Note also that all three rows **delivered**: that
is the reason a gate is needed rather than a test.

- **Source.** Bank audit 2026-09-18; the bank had no class-based BP at all. The `#5003` half added
  2026-09-19 from issues #331/#332, with `Ens.BusinessProcess.OnResponse`'s body read from
  `%Dictionary.CompiledMethod` and `$$$NotImplemented` resolved to its message text.
- **Validity.** Verified against IRIS for Health 2026.1 in a running production, both `pResponseRequired`
  variants. The `#5003` half was first verified only at the source; it has since been verified **by
  terminating a process** — a hand BP with the default `pResponseRequired` and no override logged
  `ERROR #5003` / `<Ens>ErrBPTerminated`, while the same class passing `0` ran clean, and both delivered
  to the operation.
- **Severity.** High — one half drops the reply and reports success, the other terminates on every reply
  while the circuit still delivers. The second half is the one the Stop gate blocks on.
- **Example.** `examples/ch05_bpl_dtl/bp-class-based-async.cls`

### 5.13 Calling a function from a DTL — the two forms have opposite rules and the wrong one is silent

A DTL calls a **built-in** with `..` and a **custom** FunctionSet method with `##class()`. Those are
not stylistic alternatives; each context rejects the other form, and the *third* form — bare —
compiles everywhere and fails at runtime. All six combinations measured on 2026.1:

| context | form | compile | runtime |
|---|---|---|---|
| DTL, built-in | `..Strip(x,"<>W")` / `..Lookup(t,k,d)` | ✓ | **works** |
| DTL, built-in | `Strip(x,…)` / `Lookup(t,k,d)` — bare | ✓ | **`<UNDEFINED>`** |
| DTL, custom | `##class(Pkg.FunctionSet).Norm(x)` | ✓ | **works** |
| DTL, custom | `..Norm(x)` | **fails** `MPP5392 No such method` | — |
| DTL, custom | `Norm(x)` — bare | ✓ | **`<UNDEFINED>`** |
| business rule, custom | `AlreadyReportedErr(…)` — bare | ✓ | **works** |
| business rule, custom | `##class(Pkg.FunctionSet).Already…` | **fails** `<Ens>ErrInvalidToken` | — |

Read the last two rows against the third: **a DTL wants the call qualified and a rule wants it
bare, for the same method on the same class.** That inversion is why this is got wrong, and it is
the one-character difference people mean when they call it the most expensive mistake in a DTL.

The failures are not equally kind. `..Custom()` in a DTL and `##class()` in a rule fail at
**compile**, which is the good outcome. The **bare** form in a DTL compiles clean, so tier 2 is
green and the `<UNDEFINED>` waits for a message to flow — in production, on real data.

**`DependsOn` is mandatory on a DTL, and this is measured, not advice.** The generated `Transform`
method needs the source and target classes already compiled:

```
single batch, no DependsOn  -> FAILS
single batch, DependsOn     -> all compile
```

The failure names neither the cause nor the omission: it surfaces as
`<CLASS DOES NOT EXIST> <MessageClass> … Ens.DTL.Transform`, or as
`ERROR: Ens.DataTransformDTL.cls(Transform) of generated code compiling subclass`. A DTL without
`DependsOn` compiles only while the batch happens to reach its dependencies first — luck, not a
property of the code. `examples/ch05_bpl_dtl/dtl-order-to-vendor.cls` shipped that way for
releases and failed the moment an unrelated error perturbed the batch order.

Two smaller rules that come with the pattern: mark every FunctionSet method `[ Final ]` (EGDV
§12.1 — no polymorphism support, and without it the method is not offered as a utility function),
and always pass `..Lookup`'s third argument, the on-miss default, or a miss returns `""` and flows
on as a legitimately empty value.

**And the default is why an unnormalised key is dangerous rather than merely wrong.** Measured
against a table holding one row keyed `diabetica`:

| call | result |
|---|---|
| `%GetValue(table, "diabetica", .exists)` | `"DIA"`, `exists = 1` |
| `%GetValue(table, "  Diabética  ", .exists)` | `""`, `exists = 0` |
| `FunctionSet.Lookup(table, normalised, "UNKNOWN")` | `"DIA"` |
| `FunctionSet.Lookup(table, raw, "UNKNOWN")` | **`"UNKNOWN"`** |

The last row is the failure in one value: a missed key returns the **default** — a plausible code,
not an error — so every message is quietly mapped to the fallback and the pipeline reports success.
With `""` as the default it is worse in a different way: the miss becomes an empty field that flows
on as if the source had sent nothing.

`exists` is what separates a miss from an empty value, and it is `%GetValue`'s third, **by-ref**
argument — not a default, which is what it looks like. A row whose `DataValue` is genuinely empty
returns `""` with `exists = 1`; a missing row returns `""` with `exists = 0`.

Load a table with **delete-then-insert**, always: an INSERT alone either duplicates the key or fails,
so a non-idempotent loader breaks the second time it runs, which is the first time anyone re-runs a
deployment. Embedded `&sql` is fine in a **compiled class** — it is `&sql` sent through
`iris_execute` that is rewritten and loses `SQLCODE`.

- **Source.** Bank audit 2026-09-18; the bank had no gated FunctionSet consumer.
**Use only names that exist, and read them from the dictionary rather than from memory (#438).** The
`transformations` function table named `..Upper`, `..Lower`, `..Find` and `..Replace` until 1.134.0.
None of the four exists. `%Dictionary.CompiledMethod` lists 38 built-ins on `Ens.Rule.FunctionSet`
(2026.2), and calling each name confirms it:

| name | `$classmethod("Ens.Util.FunctionSet", name, …)` | in a DTL `<assign value=>` |
|---|---|---|
| `Upper`, `Lower`, `Find`, `Replace` | `<METHOD DOES NOT EXIST>` | `MPP5392 No such method 'Upper'` at compile |
| `ToUpper`, `ToLower`, `ReplaceStr`, `replace` | exist | `..ToUpper("abc")` → `ABC` |

**The bare form is now refused before it reaches IRIS, on Claude Code only.** `interop-conformance-gate`
denies an `iris_doc` put, or a Write of a `.cls`, whose DTL `value=`/`condition=` calls one of the 38
built-ins with no `..` (`[IIS-CG-DTL-BARE]`). The same gate denies an XML XData body that is not
well-formed (`[IIS-CG-XDATA-XML]`). The compile does catch that case, but its `#6301` names an offset
into an anonymous stream, five times over, where the gate names the file line. Neither rule fired on
any of the 56 XData blocks in the bank and its assets, or on the 10 in the skills' class fences. On
other CLIs the hook does not run (#115), and the checklist at the top of `transformations` is the only
guard.

- **Validity.** Verified against IRIS for Health 2026.1; all six call forms compiled and run.
- **Severity.** High — the surviving wrong form is invisible to every tier.
- **Example.** `examples/ch05_bpl_dtl/dtl-lookup-and-functions.cls`

### 5.14 Reading a %UnitTest verdict from a SqlProc — and how an assert-scanner reports a green for a failed run

CR-7 exists because a self-graded `[SqlProc]` is trusted far more readily than it has earned. The
honest reader is a few lines from the dishonest one, and both look reasonable.

**`DebugRunTestCase` persists nothing.** Measured on 2026.1 with a case that genuinely fails:

```
##class(%UnitTest.Manager).DebugRunTestCase("", "<case>", "", "")
  -> no rows in %UnitTest_Result.TestMethod
  -> ^UnitTest.Result not even defined
```

It writes to the **device**. So a SqlProc that calls it and returns `passed=N failed=M` is reporting
numbers it never read from the run. Results are persisted by
`%UnitTest.Manager.RunTest(<suite>, <qspec>)` with `^UnitTestRoot` pointing at a directory that
exists **on the IRIS server**; that run loads and compiles the `.cls` files under the suite
directory, and `/nodelete` keeps them.

**The row shapes**, from one run of a case with one passing and one failing method:

| table | rows |
|---|---|
| `TestMethod` | `TestBad` Status=**0** · `TestGood` Status=1 |
| `TestCase` | `<case>` Status=**0** — the failure rolls up correctly |
| `TestAssert` | `TestBad/1` AssertEquals **0** · `TestBad/2` **LogMessage 1** · `TestGood/1` AssertEquals 1 · `TestGood/2` **LogMessage 1** |

**Every method gets a trailing `LogMessage` row with Status = 1.** A reader that scans `TestAssert`
without filtering `Action`, taking the last row per method, therefore sees `LogMessage`/1 for *both*
methods. Measured, against the same failing run:

| reader | verdict |
|---|---|
| reads `TestMethod.Status` | `FAILED: TestBad (1 of 2)` |
| scans `TestAssert` | **`passed=2 failed=0`** |

**So read `TestMethod.Status`.** It is the verdict, already rolled up, one row per method. If you must
touch `TestAssert`, filter `Action <> 'LogMessage'` — but the status you want is one table up.

**And no rows is not a pass.** The same two readers, asked about a case that never ran:

| reader | verdict |
|---|---|
| correct | `NO RESULTS … nothing was persisted` |
| naive | **`passed=0 failed=0`** |

An empty result set and a clean one are the same answer to a counter. Treat zero rows as "no verdict
exists", never as success.

The ID is a `||`-delimited composite — `<instance>||<suite>||<case>||<method>` — so
`$Piece(id, "||", 4)` locates the method node. It is not a `%List`, which is worth stating because
the shape invites `$ListGet` and that returns nothing useful.

**Clearing results: use `%KillExtent()`, never `Kill` on the global.** `%UnitTest.Result.TestInstance`
stores into `^UnitTest.Result`, so killing that global looks like a clean sweep. Measured, it is not:
afterwards `DELETE FROM %UnitTest_Result.TestInstance` returns `SQLCODE=100` (nothing to delete — the
data really is gone) while `SELECT COUNT(*)` still returns **2**, because the **indices were left
behind**. `%DeleteExtent()` then fails with `#5764 could not delete all instances`. `%KillExtent()`
clears data and indices together and the count goes to 0.

That is the general rule for any persistent class, not a quirk of `%UnitTest`: kill a class's
`DataLocation` global directly and you orphan its indices, leaving a table whose `COUNT(*)` disagrees
with its own contents.

- **Source.** Bank audit 2026-09-18. The row proposing this sample described "the 3-arg `DebugRunTestCase`"; measured, it takes five parameters and persists no results at all.
**Two more ways to read the wrong number, both found in v1.37.0 by pointing the reader at a fresh
run.** Neither errors; each returns a confident wrong answer.

**The case name is not a prefix of the ID.** The `TestCase` ID is `<instance>||<suite>||<case>`, so
it begins with the *instance number* — a bare class name is a prefix of nothing. Measured against a
run that had just passed 8 of 8:

```
Verdict('Example.Tests.MaxLenTruncation')             ->  "NO RESULTS ... nothing was persisted"
Verdict('20||ZZS29||Example.Tests.MaxLenTruncation')  ->  "PASSED 8/8"
```

The first form is worse than an error: it reports "nothing ran" for a run that ran and passed, and
sends you to fix a test runner that is working. Match on `TestCase.Name`, which is what actually
holds the class name.

**`MAX(ID)` picks the wrong run, because the ID is a string.** `MAX()` compares lexically, so
`'9||…'` beats `'13||…'`. Order by `CAST($PIECE(ID, '||', 1) AS INTEGER)`. And scoping to a single
run is not optional — results accumulate, so an unscoped reader sums every run ever recorded:
measured, five runs of one 8-method suite reported `methods=40`, with a mutation's failure still
showing three runs after it was reverted.

**An ABORT and a failed ASSERT write to different columns — and the assert writes to both.** Measured
2026-09-21 on 2026.1, one five-method suite run through `RunTest` and read back with the query the
IRIS MCP's `iris_test` uses:

| method shape | `TestMethod.ErrorDescription` | `TestAssert` row | `TestMethod.ErrorAction` |
|---|---|---|---|
| failed assert | `There are failed TestAsserts` | the assert, with `Description` / `Location` / `Action` | empty |
| abort | ` ERROR #5002: ObjectScript error: <METHOD DOES NOT EXIST>TestX+1^Pkg.Cls.1 *%New,%Library.RegisteredObject` | **none** | the method name |
| passed | empty | the `LogMessage` row only | empty |

Two consequences. An abort creates **no `TestAssert` row**, so a reader built only on that table
reports it as a red with no detail at all. And because a failed assert *also* fills
`ErrorDescription`, a reader that consults the abort column first reports every assert failure as a
runtime error carrying the useless message `There are failed TestAsserts` — the assert column has to
win, and that precedence is load-bearing rather than cosmetic.

The frame is the other asymmetry. An assert's `Location` ends `^Pkg.Cls.cls` and its offset counts
lines **in the method body** — `Helper+1` when a private helper raised it, naming the method that
raised rather than the test method. An abort has no `Location` column: its frame is inside the error
text and names the generated routine, `^Pkg.Cls.1`. And an abort raised inside platform code can
carry **no frame at all** — `##class(%Library.DynamicObject).%FromJSON("{not json")` yields
`ERROR #5035: General exception Name 'Parsing error' Code '3' Data ''`, with no `^` to extract.

- **Validity.** Verified against IRIS for Health 2026.1; both readers were run against one real failing result set, and the abort/assert column split against a suite carrying one of each.
- **Severity.** High — this is the mechanism by which a self-graded test claims a pass.
- **Example.** `examples/ch05_bpl_dtl/unittest-sqlproc-result-reader.cls`

## 6. Adapters & connectivity

### 5.15 A bare `%String` rejects, it does not truncate — and `MAXLEN=""` has a second ceiling

A bare `%String` defaults to `MAXLEN=50`. A longer value is **rejected**, not silently shortened.
Measured on IRIS for Health 2026.1, one property, four paths:

| path | 50 chars | 51+ chars |
|---|---|---|
| `%Save()` | saved, reads back 50 | `ERROR #7201` |
| `%ValidateObject()` | `$$$OK` | `ERROR #7201` |
| SQL `INSERT` | `SQLCODE=0` | `SQLCODE=-104 … failed validation` |
| in memory after `Set` | 50 | **the full length, untouched** |

The last row is the one that matters. The value is never quietly cut: it is held intact in memory
and refused at every persistence boundary. So the symptom is an error you already have, not data you
must go looking for — and prose describing this as a silent truncation sends you hunting in the
wrong place. (Three skill sites said exactly that until v1.36.0.)

**Two things this does NOT cover, because they are different mechanisms.** A **SOAP/XML import** into
a bounded property is a different path and is unmeasured here — widen the property and the question
does not arise. And a value cut at a **separator** is unrelated: a RecordMap record separator left
empty becomes `$char(32)`, so a value containing a space really does split — silently, with `$$$OK`
(documented in the `business-services` skill, not here). Same visible symptom, different cause;
distinguishing them is the whole point, and it is why the correction above was applied at three
sites and deliberately not at that one.

**`MAXLEN=""` is unbounded up to the string ceiling, but the storable maximum is lower.** The ceiling
is `$$$MaxStringLength` = **3,641,144**. Measured on a `MAXLEN=""` property: 10,000 / 100,000 /
500,000 / 1,000,000 / 2,000,000 / 3,000,000 / 3,600,000 chars all save and read back intact. At
exactly 3,641,144 the behaviour splits:

```
%ValidateObject()  ->  OK                                     <- the value IS a legal string
%Save()            ->  ERROR #5002: ObjectScript error: <MAXSTRING>%SaveData+18^<Class>.1
```

Two lessons. The validator and the saver disagree, so "it validates" is not "it stores" — the row is
assembled into a single global node alongside the object's other data, and that assembly is what
overflows. And the error names a **generated routine** (`%SaveData` in `<Class>.1`), not your
property, so it reads like a platform fault rather than a field that is too big. `#7201` names the
field; `#5002 <MAXSTRING>` does not.

Practical rule: size text properties to the source (`MAXLEN=200` for a name, not `MAXLEN=""` for
everything), use `MAXLEN=""` for genuinely unbounded free text, and switch to
`%Stream.GlobalCharacter` well before the ceiling rather than at it.

- **Validity.** Verified against IRIS for Health 2026.1 — compiled and executed.
- **Severity.** Medium (the data is safe; the cost is time spent diagnosing the wrong failure).
- **Example.** `examples/ch05_bpl_dtl/msg-maxlen-boundaries.cls`,
  `examples/ch05_bpl_dtl/tdd-maxlen-truncation.cls`

### 5.16 `ConvertDateTime` validates ranges, never the calendar — and the `$ZDATEH` equivalent is not equivalent

`Ens.Util.FunctionSet.ConvertDateTime(value, informat, outformat, outf)` is the most-used date
function in a DTL. The five format pairs the `transformations` skill carries as "Verified
conversions" were executed on IRIS for Health 2026.1 and **all five are exactly right**. What the
table did not say is where the function stops caring.

It validates the numeric **ranges** of the fields and never the **calendar**, which splits bad input
into two silent failure modes with different signatures:

| input | result | why it matters |
|---|---|---|
| `31/02/1958` | `1958-02-31` | February has 28 days |
| `30/02/1958` | `1958-02-30` | |
| `29/02/2023` | `2023-02-29` | 2023 is not a leap year |
| `31/04/1958` | `1958-04-31` | April has 30 days |
| `32/01/1958`, `00/01/1958`, `31/13/1958`, `31/00/1958`, `99/99/9999`, free text | **returned unchanged** | the raw text reaches the column and fails at the JDBC bind, far from the DTL |

The first group is the dangerous one. The output is **well-formed** — it satisfies a length check, a
regex, a `LIKE '____-__-__'` and any eyeball — and it is not a date, so it travels. Neither group
raises anything, so "it came back looking like a date" is evidence of nothing.

**The "raw ObjectScript equivalent" is not equivalent.** `transformations` offered
`$ZDATE($ZDATEH("22/07/1958", 4), 3)` as the same operation. Measured side by side:

| input | `..ConvertDateTime` | `$ZDATE($ZDATEH(…))` |
|---|---|---|
| `31/12/1958` | `1958-12-31` | `1958-12-31` |
| `31/02/1958` | `1958-02-31` | `<ILLEGAL VALUE>` |
| `32/01/1958` | unchanged | `<ILLEGAL VALUE>` |
| `99/99/9999` | unchanged | `<ILLEGAL VALUE>` |

`$ZDATEH` checks the calendar and throws; `ConvertDateTime` does not and returns something. The word
"equivalent" hid the single property you would choose between them for. Prefer `..ConvertDateTime`
in a DTL for the reasons that still hold — it is in the function picker and round-trips through the
visual editor — but choose it knowing it will not refuse 31 February, and validate separately when
that matters.

**`%Q` is a full ODBC timestamp and it is the default for both format arguments.** So
`ConvertDateTime(x, "%d/%m/%Y", "%Q")` yields `1958-07-22 00:00:00.000`, which a `DATE` column will
not take — and `ConvertDateTime(x)` with no formats at all returns the value **unchanged**, because
`in` defaults to `%Q` and the input does not match it. A no-op that reads like a conversion.

**That is not an instruction to validate the calendar yourself (#437).** A `DATE` column refuses all of
these at INSERT (§1.21 has the measured table), so a flow that only rejects and alerts needs nothing more
than the conversion. Check the calendar in the DTL only when the spec routes impossible dates somewhere
as records, or when the destination is a `VARCHAR` column or a file and would store them. A leap-year
check written for a hospital-menu exercise, as happened in one workshop, is code no requirement asked for.

- **Validity.** Verified against IRIS for Health 2026.1 — compiled and executed.
- **Severity.** High (both failure modes are silent, and one of them produces something that looks like a date).
- **Example.** `examples/ch05_bpl_dtl/tdd-convertdatetime-cheatsheet.cls`

### 5.17 Loading a lookup table: embedded `&sql` is NOT compile-verified, and a reload without a transaction leaves a partial table

**Embedded `&sql` does not check table or column names when the class compiles.** Measured on IRIS
for Health 2026.1, with forced fresh compiles and a positive control proving the detector reports
real compile errors (`#1054`):

| statement | compile | runtime |
|---|---|---|
| correct | clean | `SQLCODE = 0` |
| `(TableName, KeyNam, DataValue)` — column typo | **clean** | `SQLCODE = -29` *Field 'ENS_UTIL.LOOKUPTABLE.KEYNAM' not found* |
| `INSERT INTO Ens_Util.LookupTabl` — table typo | **clean** | `SQLCODE = -30` *Table not found **compiling embedded cached query*** |

The platform says why in its own message: an embedded query is compiled on its **first execution**.
So `&sql` buys nothing over dynamic SQL for name checking, and a loader's only real protection is to
check `SQLCODE` after every statement and then **count the rows it actually loaded**.

(`&sql` still earns its place for the reason `lookup-tables` gives: inside a compiled `[SqlProc]` the
macro sets the bare `SQLCODE` the idiom expects, whereas the MCP's `iris_execute` rewrite binds it to
a generated local, so `If SQLCODE<0` is `<UNDEFINED>` — *after* the write has gone through.)

**A reload that fails midway, without a transaction, leaves the table in a state that is neither old
nor new.** Measured:

```
seeded with 2 rows
non-transactional reload (DELETE, good INSERT, bad INSERT) fails at SQLCODE=-29
    -> the table holds 1 row. Permanently.
the same sequence inside TSTART … TROLLBACK
    -> mid-transaction it holds 1; after TROLLBACK it holds 2 — the old content, intact.
```

One row is the worst of the three outcomes. Every key that happened to load still resolves, and
every key that did not returns `""` with `exists = 0` — which is exactly what a key that was never
meant to exist returns. No reading of the table distinguishes them. `DELETE` + bulk `INSERT` inside
one transaction is the fix, and the `lookup-tables` skill already prescribes it under
"Canonical worked-example shapes" — a few lines from the snippet that omitted it.

A loader should therefore: bracket the whole load, check `SQLCODE` after every statement, count
rows before committing, and **return the count rather than a bare `"OK"`** — a verdict that cannot
establish what it claims is the same defect as a test that grades itself.

- **Validity.** Verified against IRIS for Health 2026.1 — compiled and executed.
- **Severity.** High (a half-loaded table returns plausible values and raises nothing).
- **Example.** `examples/ch05_bpl_dtl/lookup-bootstrap-sqlproc.cls`,
  `examples/ch05_bpl_dtl/tdd-lookup-bootstrap.cls`

### 5.18 A misspelled %UnitTest lifecycle callback is never invoked — and `GetEventLog`'s window floor is not its argument

**The four callbacks, exactly.** All are instance `Method`s returning `%Status`:

| callback | arguments |
|---|---|
| `OnBeforeAllTests()` | **none** |
| `OnAfterAllTests()` | **none** |
| `OnBeforeOneTest(testname)` | one |
| `OnAfterOneTest(testname)` | one |

That asymmetry is the trap — the per-test pair takes a name, the all-tests pair takes nothing, so an
argument copied from one to the other looks right.

**Three ways to get it wrong, and only one is silent:**

| mistake | outcome |
|---|---|
| declared `ClassMethod` | `ERROR #5477` at compile: *keyword 'ClassMethod' must be '0'* — **loud** |
| misspelled (`OnBeforeAllTest`) | compiles clean, **never invoked** — silent |
| an extra *defaulted* argument | compiles clean, **and still runs** — harmless |

Measured with a marker global: `extra-arg ran=1 | misspelled ran=NO`. A cleanup that is never invoked
does not fail the run it belongs to — it fails the **next** one, by leaving rows behind, and it fails
it in the direction of *passing*, because the next run's assertions are satisfied by the previous
run's data.

**`GetEventLog`'s top node IS the count**, so the conventional `For i=1:1:$G(Log)` bound is correct:
`GetEventLog("all","",0,.Log,.new)` gave `Log=287`, `new=287`, and a `$Order` walk agreed.

**But the window floor is not the `baseId` argument — it is the HIGHER of `baseId` and the instance's
`BaseLogId`.** Measured, `MAX(ID)=287`:

| `BaseLogId` | `baseId` | rows |
|---|---|---|
| 287 | 0 | 1 |
| 287 | 1 | **1** — the argument is ignored |
| 0 | 0 | 287 |
| 0 | 287 | **1** — here the argument wins |
| unset | 1 | 287 |

So you can only ever **raise** the floor: passing a smaller `baseId` cannot widen the window, and
`baseId = 0` does not mean "from the beginning" — it means "whatever `BaseLogId` says".

This interacts with advice the plugin gives and is right to give. `tdd` says to seed `BaseLogId` in
`OnBeforeAllTests` from `MAX(ID)`, which correctly scopes every later read to this run. The
consequence, nowhere written down before, is that **no argument can then reach back past it** — a test
that believes it is reading "the whole log" is reading a handful of rows.

Which is why an absence claim needs a non-empty window. "No error was logged" over a window of zero
entries passes, and nothing in the assertion says how much it examined. Establish the window is
non-empty first.

- **Validity.** Verified against IRIS for Health 2026.1 — compiled and executed.
- **Severity.** High (a cleanup that never runs makes the *next* run pass over stale data).
- **Example.** `examples/ch05_bpl_dtl/tdd-lifecycle-and-eventlog.cls`

### 5.19 `<flow>`/`<sync>` fan-out: an async `<call>` that no `<sync>` awaits completes the process green

`bpl` recommends this shape for parallel work and then says, correctly, **"do not generate a wall of
`<call>`/`<sync>`/`<reply>` BPL XML from a vague description — it'll be wrong in ways that are subtle
to debug."** Until v1.44.0 there was no template to copy instead, so the options were improvising the
thing the skill forbids, or opening the graphical editor — which on some IRIS versions strips
`XData BPL` on first open (§5.7).

**The three elements**, with attribute names taken from `Ens.BPL.Flow` / `Ens.BPL.Sync` /
`Ens.BPL.Call` rather than guessed:

| element | what it does | attributes that matter |
|---|---|---|
| `<flow>` | container; each child `<sequence>` is one parallel branch | `Name` |
| `<call async='1'>` | starts a branch without waiting | `Async`, `Name`, `Target` |
| `<sync calls='A,B'>` | waits | `Calls`, `Type` (default `all`), `Timeout`, `AllowResync` |

`calls` is a comma-separated list of `<call>` **names** — not targets, not branch names. That join is
made by string matching, so a typo in it is a silent miss.

**The silent defect.** Measured on 2026.1 — both of these compile clean:

```
<sync calls='AskVendor,AskLab'/>    correct
<sync calls='AskVendor'/>           AskLab is never awaited — COMPILES CLEAN
```

Omitting the `<sync>` entirely is equally clean. The process then reaches its end activity with a
call outstanding and **completes**. The Visual Trace shows a completed process; the response the
un-awaited call would have contributed is simply absent from the aggregate, and nothing is logged,
because nothing went wrong — the process did what its definition said.

There is no compile-time check that every async call is awaited, so the fix is an audit that reads
the definition back: `%Dictionary.XDataDefinition.%OpenId("<class>||BPL")`, whose `Data` is a stream.
Scan it **element by element** (split on `<`), not line by line — a line-based scan reports
`OK: 1 async call(s), all awaited` for a two-call process written on one line, which is a clean bill
of health it has not earned.

**Aggregate in `context`, not locals.** Context properties survive the calls; a local set inside a
`<code>` activity does not, because the process is saved and resumed around each async boundary.
That is what decides where the aggregation step can live at all.

- **Validity.** Verified against IRIS for Health 2026.1 — the template compiled, the audit executed.
- **Severity.** High (the process completes successfully with responses unprocessed).
- **Example.** `examples/ch05_bpl_dtl/bpl-flow-sync-aggregate.cls`,
  `examples/ch05_bpl_dtl/utl-bpl-sync-audit.cls`,
  `examples/ch05_bpl_dtl/tdd-bpl-sync-audit.cls`

### 5.24 A message carrying the same data twice: fill both, and never read the collection as a scalar

A modern producer sends a typed collection; an older consumer still reads a delimited string. The message
ends up carrying both, and a transform is the only thing keeping them in step. Three measured failures sit
on that path, in increasing order of how much they cost.

**One: the unfilled side is silently empty.** Fill only `SupplyList`, save, read the legacy property:

| read | value |
|---|---|
| `msg.Supplies` | `""`, length 0 — no error, no log entry |
| `msg.SupplyList.Count()` | `2` — the data is there, on the other property |

So a legacy Business Operation doing `$Piece(msg.Supplies, "|", 1)` gets an empty field and carries on.

**Two, and worse: the collection read as a scalar is not empty.** A consumer that reaches for the typed
property as if it were the string gets an **OREF**:

```
$Piece(msg.SupplyList, "|", 1)   ->   41@%Collection.ListOfDT
```

A guard written as `if value '= ""` **passes** on that, and `41@%Collection.ListOfDT` travels downstream as
data. Empty is recoverable; an OREF in a vendor feed is a support call.

**Three: the legacy representation is lossy, and silently so.** An item that itself contains the delimiter
cannot be expressed. Measured, `["PEN|LATEX", "GAUZE"]` serialises to

```
PEN|LATEX|GAUZE       -> read back as THREE items, from two
```

Nothing raises. A transform that bridges the two representations must therefore **reject** such an item
rather than emit a string that round-trips to different data. `$$$ThrowStatus` inside a DTL `<code>` block
does that: measured, `Transform()` returns the error and leaves the target unset.

**The bridge has one gotcha.** `$ListToString` will not take the collection:

```
$ListToString(msg.SupplyList, "|")               RAISES <LIST>
$ListToString(msg.SupplyList.Serialize(), "|")   "PEN|LATEX"
```

`Serialize()` is what turns the collection into the `$List` that `$ListToString` wants.

**And one guard NOT to write.** `$select(<collection>.Count()=0:"", 1:...)` around that call is inert:
measured, `Serialize()` of an empty collection is `""` and `$ListToString("")` is `""`. It was in the first
draft of the example, and deleting it left the suite green — which is how it was found. A check no mutation
can break is a check that does nothing; the delimiter collision is the one that earns its place.

**Finally, treat the shape as temporary.** Two properties holding one fact can disagree and nothing will
tell you they have. Carry the legacy property only while its consumer exists, and note that its `MAXLEN`
is a hard ceiling on how many items can be expressed at all.

- **Source.** Verified against IRIS for Health Community 2026.1, 2026-09-19: the dual-representation
  message saved and read back, the OREF rendering captured, `$ListToString` tried both ways, the collision
  case serialised, and `$$$ThrowStatus` in a DTL `<code>` block confirmed to fail the transform.
- **Validity.** Still valid.
- **Severity.** High — one path is silently empty, the other silently a plausible wrong value.
- **Example.** `examples/ch05_bpl_dtl/msg-dual-representation.cls`,
  `examples/ch05_bpl_dtl/dtl-fill-both-representations.cls`,
  `examples/ch05_bpl_dtl/tdd-fill-both-representations.cls`

### 5.23 Asserting a BPL ran: `$IsObject(resp)` passes on a process that failed every call

`tdd`'s gated snippet asserted a BPL had worked with exactly two lines:

```objectscript
Do $$$AssertStatusOK(..SendRequest("BP.MyProcess", req, .resp, 1, 30))
Do $$$AssertEquals($IsObject(resp), 1, "Got a response back")
```

Against the §5.21 defect — a `<catchall>` that records a fault and never propagates it — **both pass on a
run where the only `<call>` failed.** Measured, the same failing input sent to two BPLs in one production:

| target | fault handling | `SendRequest` | `$IsObject(resp)` | `response.StringValue` |
|---|---|---|---|---|
| `BP.SwallowedFault` | records, does not propagate | **`$$$OK`** | **1** | `caught: ERROR #5001: …` |
| `BP.SwallowedFault` (happy input) | — | `$$$OK` | 1 | `none` |
| `BP.ScopedOrder` | records **and** propagates (§5.21) | **ERROR** | — | — |

The third row matters as much as the first: the propagating shape **is** caught by `$$$AssertStatusOK`
alone. So the gap belongs to the BPL's fault handling, not to BPL, `SendRequest` or `TestProduction` —
and a suite that only ever tests honest processes will never notice.

**What does discriminate**, all measured on the failing session:

| signal | on the swallowed failure | on the happy run |
|---|---|---|
| `response.StringValue` | `caught: ERROR #5001: …` | `none` — the context's initial expression |
| `Ens.MessageHeader.Status` | `BO.Failing` at **8** (Error); every other header 9 | all 9 |
| `Ens_Util.Log`, `Type = 2` | **2 rows**, one naming `BO.Failing` with the `#5001` text | **0 rows** |

Note the happy-run column. "There are error rows in the log" is true of almost any instance; what makes
it a test is that the same query returns **zero** for a successful run of the same process. Assert the
difference, not the presence.

**Enum values, read from the dictionary rather than assumed** — `Ens.DataType.LogType`: 1 Assert,
**2 Error**, 3 Warning, 4 Info, 5 Trace, 6 Alert. `Ens.DataType.MessageStatus`: 8 Error, 9 Completed.

**Writing the log assertion, two things measured while getting the snippet to compile.** An embedded-SQL
host variable must be a **local**: `:..BaseLogId` fails with *"Host variable name must begin with either %
or a letter, not '.'"*, so copy the property out first. And an `&sql()` **split across lines compiles
fine** — that was a wrong guess at a `#5559`, and the real cause was a markdown blockquote that had landed
inside the fence.

**A secondary observation, on the same theme.** An early version of the fixture assigned a long string to
`Ens.StringContainer.StringValue` and overflowed it. IRIS logged `#7201 Datatype value … too long` as a
`Type = 2` row — and `SendRequest` still returned `$$$OK` with the full value readable on the response
object. A datatype violation is another failure that reaches the caller as success.

- **Source.** Verified against IRIS for Health Community 2026.1, 2026-09-19: both BPL shapes driven with
  the same failing and succeeding inputs through `%UnitTest.TestProduction.SendRequest`
  (`(Name, Req, &Resp, GetReply=0, Time=30)`, a **ClassMethod**), with headers and log rows read per
  session.
- **Validity.** Still valid.
- **Severity.** High — the assertion reports success on a process that did nothing.
- **Example.** `examples/ch05_bpl_dtl/tdd-testproduction-bpl.cls`,
  `examples/ch05_bpl_dtl/bpl-scope-swallow-fixture.cls`,
  `examples/ch05_bpl_dtl/production-bpl-assertions.cls`

### 5.22 A collection's child table exists only if you ask — and `array` and `list` disagree on the default

The projected name is `SCHEMA.Class_Property` — measured, `Example_MSG.ObsCollections_Codes`. That is the
second thing to know. The first is that **whether the table exists at all depends on the collection
type**, and the two defaults are opposite.

Four properties on one class, only the declarations differing, projections read from
`INFORMATION_SCHEMA.TABLES`:

| declaration | child table | `element_key` |
|---|---|---|
| `list Of %String` | **none** | — |
| `list Of %String(SQLPROJECTION = "table")` | yes | **integer** — the ordinal |
| `array Of %String` | **yes, unasked** | **varchar** — the key |
| `array Of %String(SQLPROJECTION = "table")` | yes | varchar |

**`array` projects by default; `list` does not.** So a developer who met child tables on an `array`
property, then wrote the obvious `SELECT` against a `list` one, gets

```
SQLCODE -30, Table 'SCHEMA.CLASS_PROPERTY' not found
```

which reads as a typo in a name that is in fact correct — the table was simply never projected. Loud,
and still expensive: it cost one cohort a dozen round-trips.

**Where a default `list` actually lives**: as a single `varchar` column on the **parent** table, holding
the `$List`. Measured — the parent's columns were `ID`, `PatientId` and `Notes varchar`, with the
projected collections absent from it. So the data is queryable but not relationally: `WHERE Notes [ 'x'`
works, `JOIN` does not.

**The child table's shape**, which decides how you join it: `<Parent>` (the parent id), `ID`, a column
named after the property holding the element value, and `element_key`. Note the last one's **type
differs** — `integer` for a list, `varchar` for an array — so a query written against one and pointed at
the other compiles and then compares an integer to a string.

**Which to use.** Add `SQLPROJECTION = "table"` when the collection is genuinely queried — reporting, a
join, an aggregate. Leave it off when the collection is only read through the object, which is the
common case for an interop message: each child table is another extent to purge, another set of indices,
and another thing to keep in step.

- **Source.** Verified against IRIS for Health Community 2026.1, 2026-09-19: four variants compiled and
  their projections read from `INFORMATION_SCHEMA`, then reproduced on the shipped bank class.
- **Validity.** Still valid.
- **Severity.** Medium — it fails loudly, but the name that fails is the correct name.
- **Example.** `examples/ch05_bpl_dtl/msg-list-collection-child-table.cls`,
  `examples/ch05_bpl_dtl/tdd-list-collection-projection.cls`

### 5.21 BPL `<scope>`: the fault handler that completes the process green

`<scope>`, `<faulthandlers>`, `<catchall>`, `<compensationhandlers>` and `<compensate>` appeared
**nowhere** in this plugin — not in the 20 skills, not in the deliverable, not in the bank. Measured
before writing this section: a grep for `<scope` over all of it returned the coverage-map row and
nothing else.

**The defect is a catchall that logs the fault and falls through.** Measured end to end on the same
fixture, one line apart:

| catchall body | the BUSINESS PROCESS's own header |
|---|---|
| records the fault and returns | `Status=9` **Completed**, `IsError=0` |
| records the fault **and `set status = $$$ERROR(…)`** | `Status=8` **Error** |

In the first case the failed call is right there in the trace at `Status=8` — and the caller is told the
process succeeded. Any assertion that reads the downstream header, or the Event Log, passes against it.
The only value that separates the two is the process's own row.

`status` is the variable the generated wrapper returns (§5.20), so assigning it is how a handler
propagates instead of swallowing. `..%Context.%LastError` is the fault the scope caught.

**The status numbers, from `Ens.DataType.MessageStatus`' own `DISPLAYLIST`** rather than from memory:
`1=Created 2=Queued 3=Delivered 4=Discarded 5=Suspended 6=Deferred 7=Aborted 8=Error 9=Completed`.
Note 4–7: the order is not the one most people guess.

**Four schema facts, each established by compiling, because every error message lists what is allowed
and never what you need.** `<scope>`'s content model, extracted by feeding the compiler an unknown
element, is:

```
(annotation?, ONE activity, compensationhandlers?, faulthandlers)
```

1. **`<faulthandlers>` is required.** A `<scope>` with no handler does not compile — *"missing elements
   in content model"*. A scope is not a grouping construct; it is a handler attachment, and the schema
   enforces that.
2. **`<catchall>` must be inside `<faulthandlers>`.** Directly under `<scope>` it gives
   *"element 'catchall' is not allowed for content model '(annotation?,(alert|assign|…))'"* — a dump of
   every element that is allowed, which never includes `catchall`.
3. **`<compensationhandlers>` must precede `<faulthandlers>`.** Reversed, it is rejected the same way.
4. **`<scope>` takes exactly one activity.** Several need a `<sequence>`.

**And the constraint that decides how a handler can be written: `<compensate>` is legal only as a
direct child of `<catchall>`.** It is in `<catchall>`'s content model and not in `<sequence>`'s.
Measured:

| catchall body | |
|---|---|
| a single `<compensate>` | compiles |
| a `<sequence>` of `<code>` | compiles |
| a `<sequence>` containing `<compensate>` | **rejected** |

Since a catchall takes exactly one activity, **a catchall can compensate, or it can do several things,
but not both.** A handler that must undo work *and* propagate has to put the logging and the
`set status` inside the **compensation handler**, leaving `<compensate>` as the catchall's only
activity. That is not a style choice; it is the only shape the schema accepts.

**One more, because it kills the process before any activity runs:** a `<context>` property's
`initialexpression` is **ObjectScript**, not a literal. `initialexpression='none'` is an undefined
variable — measured, `<UNDEFINED>%Construct+1^<class>.Context.1`, with the BP header left at
`Status=8` and not one activity executed. Quote it: `initialexpression='"none"'`.

- **Source.** Verified against IRIS for Health Community 2026.1, 2026-09-19: every schema fact by
  compiling, every status by driving messages through a started production.
- **Validity.** Still valid.
- **Severity.** High — the default handler shape reports success for a process that failed.
- **Example.** `examples/ch05_bpl_dtl/bpl-scope-catchall-compensation.cls`,
  `examples/ch05_bpl_dtl/tdd-bpl-scope-catchall.cls`,
  `examples/ch05_bpl_dtl/production-bpl-scope.cls`

### 5.20 A DTL `<code>` block lives inside a `Try`, so `Quit <expr>` will not compile

Writing the obvious early return in a DTL `<code>` block

```objectscript
 if '$isobject(tIn) { quit $$$ERROR($$$GeneralError, "...") }
```

fails with

```
#1043: QUIT argument not allowed : '"..."' : Offset:90
```

which names the `Quit` and gives no hint of what made it illegal. The reason is in the generated
`.INT` routine, not in the DTL you wrote: the `<code>` block is spliced **inside a `Try`**, and
inside a `Try` block `Quit` may not take an argument. The generator's own failure idiom, two lines
above where yours lands, is a `Set` followed by a **bare** `Quit`:

```objectscript
Transform(source,target,aux="") [ process,context ] methodimpl {
        Set (tSC,tSCTrans,tSCGet)=1,$ZE=""
        Try {
                Set target = ##class(Ens.StringContainer).%New()
                If '$IsObject(target) Set tSC=%objlasterror Quit     ; <-- the idiom
                ...
 ; ====== Start Code Block ======
 <your code goes here>
 ; ======= End Code Block =======
        } Catch thrownErr { ... Set tSC=thrownErr.AsStatus() ... }
        ...
        Quit tSC }
```

So in a `<code>` block: **`Set tSC = $$$ERROR(...)` then a bare `Quit`.** `tSC` is the variable the
method returns, a bare `Quit` leaves the `Try`, and the trailing trace still runs. `$$$ThrowStatus`
also works — the `Catch` converts a thrown error into `tSC` and logs it — but `Return <expr>` skips
the trace block, so prefer the idiom the generator already uses.

The same rule bites outside DTLs, which is why it is worth knowing as an ObjectScript fact rather
than a DTL quirk: **any** `Quit <expr>` inside a `Try { }` is `#1043`, and `Return <expr>` is the
spelling that works there.

- **Source.** Read out of the generated `.INT` for a two-line DTL, 2026-09-18, after `#1043` cost a
  compile on `dtl-fhir-redact-quickstream.cls`.
- **Validity.** Verified against IRIS for Health Community 2026.1.
- **Severity.** Medium — a compile error, so it cannot ship; but the message points away from the cause.
- **Example.** `examples/ch04_fhir/dtl-fhir-redact-quickstream.cls`

### 5.25 A rule class is a class, and the generator's only error is `<INVALID OREF>`

§5.8 gives the `<ruleSet>` structure. It does not give the **class** that carries it, and that is the
half people have to write. When it is written from memory the compiler's answer names neither the line
nor the element:

```
ERROR <Ens>ErrException: <INVALID OREF>generateRuleDefinition+10^Ens.Rule.Generator.1 -- logged as '-' number - @''
  > ERROR #5490: Error running generator for method 'evaluateRuleDefinition:MyApp.RUL.Whatever'
    > ERROR #5030: An error occurred while compiling class 'MyApp.RUL.Whatever'
```

That is a null-object error *inside the generator*. There is nothing in it to act on, so the usual
response is to start permuting the wrapper.

**WHAT ACTUALLY CAUSES IT, isolated one variable at a time on 2026.1.** Same `<ruleSet>` body in every
row; only the named thing changes:

| what was wrong | compiles? |
|---|---|
| nothing — lowercase elements, `.../rule` URI | clean |
| `XMLNamespace` = `http://www.intersystems.com/dtl` | **clean** |
| `XMLNamespace` = `http://www.intersystems.com/EnsRuleDefinition` | **clean** |
| no `XMLNamespace` bracket at all | **clean** |
| `Parameter RuleAssistant` instead of `RuleAssistClass` | **clean** |
| the **root** tag PascalCase (`<RuleDefinition>`), inner lowercase | **`<INVALID OREF>`** |
| the **root** tag PascalCase, inner PascalCase too | **`<INVALID OREF>`** |
| root lowercase, an **inner** tag PascalCase (`<RuleSet>`) | fails with `#6237 Unexpected tag in XML input: RuleSet`, naming the tag |
| elements that exist in no rule schema (`<RuleAction>`, `<Assign>`) under a PascalCase root | **`<INVALID OREF>`** |
| empty XData | fails, but with a precise `#6301` naming line and offset |

**So it is the ROOT tag specifically.** The generator looks for `ruleDefinition`; miss that and the XML
import yields no object at all, so it throws before it can report a position — there is nothing in the
message because there was nothing to report a position *about*. Miss an INNER tag and the root parsed
fine, so the importer can name the offender: `#6237 Unexpected tag in XML input: RuleSet`. That
distinction is the difference between a one-line fix and a loop of guesses, and it is invisible from
either error alone.

**The `XMLNamespace` URI is conventional, not load-bearing — and this is worth stating because it is the
first thing that looks guilty.** Compile the same rule with `.../rule` and with `.../dtl` and the
generated `.INT` routines are byte-identical apart from the routine name and checksum: same
`rule#1(All):when#1` reason string, same target. It is the natural suspect precisely because a wrong URI
*looks* like the kind of thing that would break a generator, so a wrong URI in a failing class invites
the conclusion that it was the cause. It was not. Write `http://www.intersystems.com/rule` because every
tool and every example does, not because omitting it breaks the build.

**And one shape that compiles clean and routes nothing:** a `<ruleDefinition>` with no `<ruleSet>` inside
it. The class compiles, `evaluateRuleDefinition` is generated, every message falls through, and no error
is raised anywhere. Same family as §7.1 — the rule matched nothing and said so to no one.

- **Source.** Issue #340, reporting 33 failed `iris_doc`/`iris_compile` calls across five transcripts
  from one 60-step bench, all on this generator error, against 0 for the model that already knew the
  wrapper. The issue attributed it to the namespace URI; measuring one variable at a time on
  2026-09-19 showed the URI is inert and the element casing is the whole cause.
- **Validity.** Verified against IRIS for Health Community 2026.1: eight wrapper variants compiled
  individually, and the generated `.INT` for the correct and `/dtl` URIs diffed.
- **Severity.** High — the error is undiagnosable from its own text, so the cost is paid in a loop of
  guesses rather than in one fix.
- **Example.** The complete skeleton is inline in `bpl`'s SKILL.md (and compiled by tier 3 there);
  `examples/ch05_bpl_dtl/routing-rule-fanout.cls` is the full worked case.

### 5.26 Gathering N responses into ONE target: `<foreach>` + a collection context property + `create='existing'`

"Call the same operation once per key, combine the answers into one request, make one final call."
It is an ordinary requirement — an hourly cycle for every facility, a price for every vendor — and
the declarative shape for it was in none of these skills, so the thing a model reaches for instead
is a string-merge method on a message class or a `<code>` block, which is the imperative habit §5.7
exists to break.

**It is not §5.19's `<flow>`/`<sync>`**, and the difference decides which one you want:

| | branches | order | join |
|---|---|---|---|
| `<flow>` / `<sync>` (§5.19) | written at **authoring** time | parallel | `<sync calls='a,b'>` by call NAME |
| `<foreach>` (here) | driven by the **data** | sequential | accumulated into one target |

A facility list that arrives *in the request* cannot be a `<flow>`: you would have to know N when
you wrote the XML.

The template is `examples/ch05_bpl_dtl/bpl-foreach-accumulate.cls` with
`dtl-append-into-existing.cls`. Four things make it work, and three of them are silent when wrong:

1. **`instantiate='1'` on the target context property.** `create='existing'` hands the DTL the
   object the process is holding. Handed a null one, it has nothing to fill.
2. **`action='append'` on the response assign.** `set` keeps only the last answer.
3. **`<scope>` INSIDE the `<foreach>`.** One failed call becomes a recorded skip and the loop goes
   on; a `<faulthandlers>` outside the loop ends the process on the first failure.
4. **`create='existing'` on the DTL.** `transformations` presents this attribute for
   *subtransforms* only — "the caller has already initialised the target". Same attribute, second
   use: it is what lets a BPL call one DTL once per turn and have each call ADD to one target.

Why (4) works, read off the generated thread code rather than assumed:

```
Set iscTemp = context.Batch
Set status  = ##class(Example.DT.AppendCycle).Transform(source, .iscTemp, aux)
Set context.Batch = iscTemp
```

The DTL fills the object it was handed, so the same OREF comes back and the appends survive the
turn. `create='new'` **compiles identically** and the process then delivers only the last answer,
with nothing in the Event Log. `tdd-foreach-accumulate.cls` asserts on state after the SECOND call
for exactly that reason — a `create='new'` mutant is killed by three of its four tests.

#### `<transform aux='...'>` is parsed by nothing — the value arrives EMPTY

The natural way to tell that DTL *which* facility an answer came from is `aux`, and it looks
supported from every direction: `aux` is documented for DTLs (the third argument of `Transform()`,
filled by the router for a rule's `<send transform>` — `aux.RuleReason`, `aux.RuleUserData`), and
`Ens.BPL.Transform` **carries an `Aux` property** whose own comment reads *"the name of the
auxiliary value passed to the Transform() method"*, which its code generator emits and its XML
writer writes back.

**`Ens.BPL.Parser:parseTransform` reads three attributes.** Measured on IRIS for Health 2026.1
(Build 235U), the whole 31-line method:

```
Set tTransform.Class  = ^||%ISC.Ens.BPLData(..Key,pIndex,"a","class")
Set tTransform.Source = ^||%ISC.Ens.BPLData(..Key,pIndex,"a","source")
Set tTransform.Target = ^||%ISC.Ens.BPLData(..Key,pIndex,"a","target")
```

No `aux`, and none of the attribute names the parser reads across all BPL elements is `aux` or a
variant. So `<transform class='...' source='...' target='...' aux='context.Key'/>` compiles clean
and generates `Transform(source, .iscTemp, "")`. No compile error, no runtime error, and a DTL line
that reads `aux` produces empty output while everything else about the transform works — which is
how it was found: appended items correct, the key column blank.

This is a **missing BPL feature, not a broken documented one**: the BPL `<transform>` element
documents only `class`, `source` and `target`, in both the BPL reference and *Developing BPL
Processes*, and the Portal BPL editor has no field for it either.

**Carry the value instead, in this order:**

1. **On the source message.** `Example.MSG.FacilityCycleRsp.FacilityCode` exists for this reason —
   the operation echoes the key back and the transform reads it off `source`.
2. **On the target, before the `<transform>`.** With `create='existing'` the DTL receives that same
   object, so the target is a declarative channel from the process into the DTL.
3. **Keep `aux` for DTLs called from a routing rule or from code**, where the platform fills it.

### 6.1 Generated SOAP/WSDL gotchas — patterns to fix on every import

When you import a vendor WSDL in Ensemble/IRIS, the generated SOAP client classes nearly always need at least one of these patches.

#### 6.1.1 `wsp:PolicyReference` (#6447) compile failure — confirmed at SEVEN customer sites

**Symptom.** The generated `*HTTPPortConfig` class fails to compile with `ERROR #6447: Elemento inesperado, wsp:PolicyReference, de namespace WS-Policy en el bloque XData de %SOAP.Configuration`.

**Fix.** Either (a) add `Parameter REPORTANYERROR = 0;` to the offending class and rename `…Config` to `…ConfigBACKUP`, OR (b) strip the `wsp:PolicyReference` block from the WSDL before regenerating, OR (c) delete the generated `XData OnConfigurationCompile` block. The WS-Policy assertion is not used at runtime by the Ensemble client; the actual policy (TLS, signing) is configured separately in the BO.

- **Validity.** Still valid in current IRIS; SOAP wizard still emits this XData block from WSDLs that contain WS-Policy.
- **Severity.** High.
- **Example.** `examples/ch06_adapters/soap-wsdl-policyreference-fix.cls`

#### 6.1.2 Vendor WS rejects `xsi:type`

Even with type info matching the schema, vendor SOAP server returns errors when `xsi:type` attributes appear in the request. **Fix:** set `Parameter OUTPUTTYPEATTRIBUTE = 0;` on the generated SOAP client class.

- **Severity.** Medium.
- **Example.** `examples/ch06_adapters/soap-xsi-type-suppress.cls`

#### 6.1.3 XML namespace alias must literally be `urn`

Vendor WS returns errors unless the body element's namespace prefix is literally `urn` — usually
because someone built the vendor side from a SoapUI sample, which writes `<urn:Op>`. IRIS writes the
same element as `<Op xmlns="urn:…">` (the `s` on the Envelope is the XML Schema prefix, not the
body's). Both are the same XML; a parser that matches on the string `urn:` rejects the second.

The earlier fix — "instantiate the SOAP client manually so the namespace prefix can be set" — named no
mechanism, and a SOAP BO's adapter already holds the client instance. Measured on 2026.2 against
`%SOAP.WebBase` / `%SOAP.WebClient`, with the request captured by a `Transport` instead of sent:

| | what the body says |
|---|---|
| default, qualified client (`elementFormDefault="qualified"`) | `<GetStatus xmlns="urn:…">` |
| + `client.%AddEnvelopeNamespace(ns, "urn")` | **unchanged** — `xmlns:urn` is declared on the Envelope and never used |
| unqualified client (`Parameter ELEMENTQUALIFIED = 0`), nothing registered | `<types:GetStatus><code>` |
| + `%AddEnvelopeNamespace(<TYPENAMESPACE>, "urn")` | **`<urn:GetStatus><code>`** |
| + the same for `NAMESPACE`, when `TYPENAMESPACE` differs | `<types:GetStatus>` — declared, unused |
| the next call, nothing registered again | `<types:GetStatus>` |
| qualified client writing its own body (`WriteSOAPBodyMethod`) | `<urn:GetStatus xmlns:urn="…"><urn:code>` |

So:

1. **The call is `%AddEnvelopeNamespace(<type namespace>, "urn")`**, documented on `%SOAP.WebBase`.
   The type namespace is `TYPENAMESPACE`, or `NAMESPACE` when that is unset; a prefix registered for
   any other namespace is accepted and ignored.
2. **It lasts one call.** `InvokeClient` ends with `Set ..NamespacesOut = ""`, and
   `EnsLib.SOAP.OutboundAdapter` builds `%Client` once, when `WebServiceClientClass` is applied, then
   reuses it. Registered in `OnInit`, the prefix is on the first message a job sends and on none
   after it — nothing errors and nothing is logged. Register it before **every** `InvokeMethod`.
3. **It is used only by an element-unqualified client.** A qualified body is written in the default
   namespace whatever is registered (`BeginSOAPEnvelope` ends with
   `namespaces.DefaultNamespace = typeNamespace`). Do not flip `ELEMENTQUALIFIED` to get a prefix: it
   moves every child out of the vendor namespace. For a qualified client the remedy is to write the
   body: set `WriteSOAPBodyMethod` inside the operation and clear it after, since the client does not
   reset it. **The doc comment's signature for that method is wrong** — it shows no return type, but
   `WriteSOAPMessage` calls it as `Set sc = $method(...)`, so a method written as documented raises
   `<COMMAND> Function must return a value` on every call. Declare it `As %Status`.
4. **Patch the generated client in place (§6.1.7); do not subclass it.** A subclass that only
   overrides a parameter fails every call with `<CLASS DOES NOT EXIST> <Subclass>.<Method>` — the
   web-method descriptor classes are generated only for methods the class defines itself.

- **Validity.** Verified against IRIS for Health 2026.2 Build 221U, and RUN.
- **Severity.** Low (vendor-specific) — but rule 2's failure is silent after the first message.
- **Example.** `examples/ch06_adapters/tdd-soap-urn-prefix.cls` (the oracle, mutation-checked) with
  its fixtures `soap-urn-prefix-client-fixture.cls`, `soap-urn-prefix-unqualified-fixture.cls` and
  `soap-capture-transport-fixture.cls`. The two patterns are the `soap-bo` skill's assets:
  `assets/soap-bo-urn-prefix.cls` (the BO) and `assets/soap-urn-prefix-body-writer.cls` (the
  qualified-client remedy).
- **The fixture is general.** `soap-capture-transport-fixture.cls` tests any SOAP client or SOAP BO offline:
  any object with `DoSOAPRequest(Client, Action, OneWay, requestStream, .responseStream)` can be set
  as `client.Transport`, and it receives the exact request bytes.

#### 6.1.4 `Required` flags on generated properties break the call

Vendor WS chokes when IRIS validates the message has all required fields and refuses to send because one is missing — yet the WS would have accepted the partial message. **Fix:** drop `REQUIRED=1` from the generated SOAP type properties.

- **Severity.** Medium.
- **Example.** `examples/ch06_adapters/soap-required-flag-drop.cls`

#### 6.1.5 Strongly-typed dates/times rejected by vendor; downgrade to `%String`

Where the WSDL specifies `xs:date` / `xs:time` and the vendor server cannot actually parse the typed values, change the generated property to `%String`. The transmitted lexical form (`2020-03-02`, `11:00:00`) is correct anyway.

- **Severity.** Medium.
- **Example.** `examples/ch06_adapters/soap-typed-dates-to-string.cls`

#### 6.1.6 `RESPONSENAMESPACE` doesn't match what the vendor actually returns

The WSDL specifies one response namespace but the actual SOAP responses come back with a different one. **Fix:** edit the generated proxy and override `Parameter RESPONSENAMESPACE` to the actual value. **General rule: don't trust the WSDL — sniff the actual response, then adjust.**

- **Severity.** Medium.
- **Example.** `examples/ch06_adapters/soap-response-namespace-override.cls`

#### 6.1.7 Generated classes ARE meant to be edited — document every patch

The naming rule (`<Pkg>.WSC<Name>` sub-package, see §1.1) is partly motivated by this: generated SOAP/XSD classes need to be regeneratable in isolation, AND every patch needs to be reapplied each time. Document every patch in the class header. A useful pattern: prefix every author-edit line with `/// <initials><date><tag>:`.

**Search for the tag, never for the slashes.** IRIS stores a member-level doc comment as `/// ` plus
the text, so `///PYD20260513:` written above a property comes back from the namespace — through an
export, an `isfs` edit or `iris_doc(mode=get)` — as `/// PYD20260513:`. A grep for `///PYD20260513:`
then misses exactly the patches that sit above properties, which is where §6.1.4 and §6.1.5 put them.
Grep for `PYD20260513:`, and write the space yourself so disk and namespace agree. Inside a method
body the line is kept as written. Measured on 2026.2.

- **Severity.** Low (process).

### 6.2 Per-BO `Alt.SOAP.WebClient` for SOAP tracing

Rather than relying on the global `^ISCSOAP("Log")` toggle (which forces all components in a namespace to share one log file), change every generated SOAP proxy's superclass from `%SOAP.WebClient` to a customer-internal copy (`Alt.SOAP.WebClient`) and add a `SoapLogFile` setting on each BO. This gives one log file per BO, settable from the Portal at runtime.

```objectscript
Property SoapLogFile As %String(MAXLEN="512") [ InitialExpression = "" ];
Parameter SETTINGS = "<...>,SoapLogFile";

Method OnMessage(...) {
    If (..SoapLogFile'="") {
        set ^ISCSOAP("Log")="ios"
        set ^ISCSOAP("LogFile")=..SoapLogFile
    }
    // invoke proxy...
    If (..SoapLogFile'="") { set ^ISCSOAP("Log")="" }
}
```

**Caveat.** The `^ISCSOAP` global is process-scoped; this still has races in heavy multi-process scenarios. Treat as a debug aid, not always-on tracing.

- **Validity.** Still valid.
- **Severity.** High (debuggability).
- **Example.** `examples/ch06_adapters/alt-soap-webclient-tracing.cls`

### 6.3 HTTP Basic auth in a SOAP service: parse `HTTP_AUTHORIZATION` in `OnPreWebMethod()`

When you can't (or don't want to) put authentication at the gateway and the inbound is SOAP, do it in `OnPreWebMethod()` — but you MUST use `EnsLib.SOAP.InboundAdapter` (not an adapter that strips headers).

- **Severity.** Low.

### 6.4 SQL adapter: use the ParmArray forms for typed parameters

**Bind parameters with an explicit SQL type — `ExecuteUpdateParmArray()` / `ExecuteQueryParmArray()` — rather than letting the driver guess.**

`ExecuteUpdate(sql, p1, p2, …)` carries no type information, so the adapter asks the driver via ODBC `SQLDescribeParam`. Several JDBC drivers cannot answer, and IRIS then falls back to **SQL type 12, VARCHAR** (ESQL §8.2.2.1, scenario 3). Everything becomes a string: an empty value binds as an empty VARCHAR instead of a typed NULL, so a nullable `DATE` or `NUMERIC` column either rejects the row or silently stores a zero; a `%Date` binds as its internal day count. The usual workaround — concatenating values into the statement text, with `NULL` spliced in by hand — is both an injection surface and exactly what these methods exist to remove.

Three rules, all verifiable:

- **Type parameter 1 or type nothing.** The adapter decides whether to honour your descriptors by testing `$D(pParms(1,"SqlType"))||$D(pParms(1,"CType"))` — parameter **1 only** (`EnsLib.SQL.OutboundAdapter::privPrepare`; stated in ESQL §8.2.2). Leave parameter 1 untyped and every other descriptor is ignored, silently.
- **The top level of the array is the parameter COUNT**, not a value: `set parms = 4`.
- **`Kill` the array before every call.** ESQL §8.2.2: *"If you execute multiple queries that use the parameter array, kill and recreate the parameter array before each query."* A stale subscript is bound without complaint.

**The macros need an `Include`, and there are two spellings — both real.** Neither is automatic in an `Ens.BusinessOperation`: without it you get `MPP5610 Referenced macro not defined`, which reads like a typo. `Include EnsSQLTypes` gives the mixed-case set — `$$$SqlVarchar` 12, `$$$SqlInteger` 4, `$$$SqlNumeric` 2, `$$$SqlDecimal` 3, `$$$SqlDouble` 8, `$$$SqlChar` 1 — and `Include %occODBC` gives the same values under UPPERCASE names.

**Date/time has four families, and picking the wrong one is silent.** Verified by compiling the macros and printing their expansions on 2026.1: legacy `$$$SqlDate`/`$$$SqlTime`/`$$$SqlTimestamp` = **9 / 10 / 11**; ODBC 3.x `$$$SqlTypeDate`/`$$$SqlTypeTime`/`$$$SqlTypeTimestamp` = **91 / 92 / 93**; **JDBC aliases** `$$$SqlJDate`/`$$$SqlJTime`/`$$$SqlJTimeStamp` = aliases of the ODBC 3.x set (**91 / 92 / 93**); and C-type aliases `$$$SqlCDate`/`$$$SqlCTimeStamp` aliasing the legacy set. `EnsLib.SQL.OutboundAdapter` runs JDBC whenever `JDBCDriver` is set, so **`$$$SqlJDate`/`$$$SqlJTimeStamp` are the semantically correct choice there** — though `$$$SqlDate` (9) is field-proven against Oracle `DATE` over Oracle JDBC across dozens of production BOs, so this is a legibility preference, not a defect to go and fix. Two collisions to know about: `$$$SqlDate` = `$$$SqlDateTime` = 9, and `$$$SqlTime` = `$$$SqlInterval` = 10 — a misremembered name in either pair still compiles. **Prefer `EnsSQLTypes` in interop code**; it is the Ensemble include and the mixed-case spelling is what existing field code uses. Both verified by compiling against IRIS for Health 2026.1.

`"SqlType"` and `"CType"` are **both** honoured — `privPrepare` contains `Set:""=tSqlType tSqlType=tCType, tCType="" ; for back compatibility we support CType used as SqlType`. `"SqlType"` is the primary name; a lot of production code uses `"CType"`, and it works — don't "fix" it.

Two historical `<SUBSCRIPT>` gotchas from the same family, kept for recognition only — both Caché 2016.2 / 2017 era, not reproduced on 2026.1:

- `<SUBSCRIPT>` at `^CacheTemp.EnsRuntimeAppData(...,"%QParms")` → moving to the ParmArray form also fixed this.
- `<SUBSCRIPT>` at `...,"%QCols"` → shorten the BO class name; long names overflowed the global subscript.

- **Source.** Emporsis 2017 §7.8 for the `<SUBSCRIPT>` pair; the typing rules verified against IRIS for Health 2026.1.
- **Validity.** Still valid, and the reason is stronger than the original note suggested — this is a data-correctness rule, not a cosmetic one.
- **Severity.** High (silent data corruption via VARCHAR coercion).
- **Example.** `examples/ch06_adapters/sql-bo-typed-parmarray.cls`

### 6.5 DIME protocol legacy support (rare)

Some legacy partner services (e.g. an e-prescription gateway) return PDF attachments via the obsolete DIME protocol (predecessor of MTOM, obsolete since 2002). Ensemble has no native DIME support; if you must integrate with a DIME-emitting service, build a `DIMEWebClient` (copy of `%SOAP.WebClient`) with extended response parsing recognising `Content-Type: application/dime`. The proxy class extends both `%SOAP.WebClient` and `DIMEWebClient` (multi-inheritance with `Inheritance = right`).

**Do NOT use DIME for any new integration — use MTOM.**

- **Validity.** Historical / Superseded.
- **Severity.** Low (legacy).

### 6.6 Java integration via JavaGateway

When a third-party library is only available as Java (e.g. a legacy partner-supplied SAML module, customer JAR), call it from Ensemble via the JavaGateway:

1. Deploy the JAR to a fixed directory (e.g. `/opt/iris/javalib/`).
2. Use Studio → Tools → Java Gateway Wizard to generate ObjectScript proxy classes.
3. Write a BO that extends `EnsLib.JavaGateway.AbstractOperation` and calls the proxy via `obj.<javaMethod>(...)`.
4. Add the JAR to the Java Gateway classpath. Two settings can do this, both under the Portal's **Additional Settings** group (the Spanish Portal renders that group heading as “Parámetros adicionales” — it is a category, not a setting name, so always search by the XML name): `ClassPath` on the Java Gateway service item (`EnsLib.JavaGateway.Service`, platform-delimited) and `AdditionalPaths` on the BO (`EnsLib.JavaGateway.AbstractOperation`, comma-delimited, appended to the service's `ClassPath`). JVM options are a separate setting, `JVMArgs` — not the classpath.

In 2025+, prefer external services or ObjectScript reimplementation (the 2017+ SAML JavaGateway pattern was superseded by the public `intersystems-ib/SAML-COS` ObjectScript implementation).

- **Validity.** Still valid; flag as **"Use sparingly in 2025+"**.
- **Severity.** Medium.
- **Example.** `examples/ch06_adapters/javagateway-bo.cls`

---

### 6.7 Custom Business Service with a bare adapter — the case where you DO write the class

Use this shape only when no prebuilt service fits: delimited files are a RecordMap (§1.11), HL7 is
`EnsLib.HL7.Service.FileService` (§2.10). Writing it otherwise means re-implementing a poll loop, a
parser and a dispatch that already exist.

What makes the shape legal is that the adapter is named by `Parameter ADAPTER` on an
`Ens.BusinessService`, so **`OnProcessInput`'s signature is yours to define**. On a prebuilt
`EnsLib.*.Service.*` the base class fixes it — and on a RecordMap/HL7 `FileService` it is
`(pInput As %Stream.Object, Output pOutput, ByRef pHint)`, the whole file, with no per-record hook.
Getting that wrong is `#5478`. Note also that `##super()` in `OnInit` is *not* needed here (the
inherited one does nothing, ESQL §6.5) but **is mandatory on a prebuilt service** (CR-14).

- **Source.** Workshop cohort 2026-09. **Validity.** Still valid. **Severity.** Medium.
- **Example.** `examples/ch06_adapters/bs-file-bare-adapter.cls`

### 6.8 REST inbound — `EnsLib.REST.Service` and the dispatch that is not a MessageMap

`EnsLib.REST.Service` extends `%CSP.REST`, so dispatch is by URL through `XData UrlMap` — **not** by
message type through `XData MessageMap`, which is the BO mechanism. A MessageMap on a REST service
is never consulted.

There is **no inbound adapter** (`Parameter ADAPTER = ""`): the web application accepts the socket.
Consequences: the service never visibly "starts", and a 404 is a **web application** problem, not a
production one. And because `%CSP.REST` dispatches to a *classmethod*, there is no instance and no
`..SendRequestAsync()` — get one with `Ens.Director.CreateBusinessService()`, which is what makes
the production item load-bearing.

- **Source.** Workshop cohort 2026-09. **Validity.** Still valid. **Severity.** Medium.
- **Example.** `examples/ch06_adapters/bs-rest-inbound.cls`

### 6.9 SQL inbound — poll a table with GenericService, and the JGService precondition

`EnsLib.SQL.Service.GenericService` is configured, not subclassed: the query, the key field and the
dispatch are settings.

**`JGService` is mandatory for any `jdbc:` DSN, and its absence is not a connection failure — the
host terminates at startup.** It must name an `EnsLib.JavaGateway.Service` item in the same
production, character for character (ESQL §2.1, §3.1). That item is required and **not** deprecated.
Without it: `<INVALID OREF> 192 initAdapterJG+2^EnsLib.JavaGateway.Common.1`, a frame naming neither
the gateway nor the item nor `JGService`.

**`KeyFieldName` is what makes the poll incremental.** Without it the same rows are re-read every
`CallInterval` and re-sent forever — a duplicate-message source that looks like a working
integration. Prefer a watermark `WHERE` clause over deleting consumed rows: a delete is
irreversible if the downstream fails, and the message is then the only copy.

- **Source.** Workshop cohort 2026-09; verified against 2026.1. **Validity.** Still valid.
- **Severity.** High. **Example.** `examples/ch06_adapters/production-sql-poll.cls`

### 6.10 File passthrough relay — `Ens.StreamContainer`, and the read that only works once

Moving a file from A to B unchanged is the commonest shape in the field and was the least
documented here: `Ens.StreamContainer` had **zero** hits across all 20 skills and the whole bank,
while `production-lifecycle` already wired `EnsLib.File.PassthroughOperation` as the canonical alert
sink.

**Write no classes.** `EnsLib.File.PassthroughService` polls, reads the file and wraps it;
`EnsLib.File.PassthroughOperation` receives it and writes it out. Verified from the operation's own
signature — `OnMessage(pRequest As Ens.StreamContainer, ...)` — the body travelling between them is
an `Ens.StreamContainer`, not a project message class and not a raw stream.

`Ens.StreamContainer` is **not** an `Ens.Request`. Its verified superclass list is
`(%Library.Persistent, Ens.Util.MessageBodyMethods, %XML.Adaptor)`. So a DTL over a relay operates on
the container and its `Stream`, not on properties — and note that `%Persistent` is leftmost, exactly
as §5.10 requires of your own message classes.

**The silent failure is the second read.** A `%Stream` keeps a read position and `Read()` advances
it. Measured on 2026.1 against a saved-and-reopened container:

| call | result |
|---|---|
| `Read(100)` | `line-1` |
| `Read(100)` again | `""` — no error, no warning, nothing in the Event Log |
| `Rewind()` then `Read(100)` | `line-1` |

The shape that produces it looks careful: log the content, then write it out. The log gets the data,
the write gets `""`, and the output file is created **empty** — so the run reports success and the
problem surfaces downstream as "the file arrived but it's blank".

The rule is therefore: **any method that reads a stream it did not create rewinds FIRST, not after.**
After is a convention you must remember at every exit path including the error ones; before is one
line that cannot be skipped, and rewinding a stream already at 0 costs nothing.

A separate business host is not at risk — message bodies travel by id and each host opens its own
instance at position 0. The exposure is entirely *within* one method, or one object passed along
in-process.

`OriginalFilename` is the only link back to the source file; the operation's `%f` substitution in its
`Filename` setting is simply a read of that property. Note also that `Filename` is a **Host** setting
while `FilePath` is an **Adapter** setting — the Portal shows both in one panel, and a setting on the
wrong target is accepted and never read.

- **Source.** Bank audit 2026-09-18; flagged by review as a prescribed-but-unmapped component type.
- **Validity.** Verified against IRIS for Health 2026.1; the read/rewind sequence was executed.
- **Severity.** High — an empty output file from a run that reported success.
- **Example.** `examples/ch06_adapters/production-file-passthrough.cls`

### 6.11 Subclassing a prebuilt Business Service — `##super()` first, and what #5478 does and does not enforce

There is one good reason to subclass a prebuilt service: extra **initialisation**. Do not subclass a
RecordMap service to reshape records — its `OnProcessInput` receives the whole file as a
`%Stream.Object` with no per-record hook, so an override replaces the loop you wanted (§1.11).
Reshaping belongs in a DTL on the router.

**`##super()` first in `OnInit`, and it matters more on some hosts than others.** `OnInit` is not
always a no-op you can safely replace. Read `Origin` out of `%Dictionary.CompiledMethod` to see
where the implementation actually lives — measured on 2026.1:

| host | `OnInit` origin |
|---|---|
| `EnsLib.RecordMap.Service.FileService` | **`EnsLib.RecordMap.Service.Standard`** |
| `EnsLib.HL7.Service.FileService` | **`EnsLib.HL7.Service.FileService`** |
| `EnsLib.File.PassthroughService` | `Ens.Host` |
| `Ens.BusinessService` | `Ens.Host` |

The first two define their **own** `OnInit` — real setup that an override silently replaces if
`##super()` is omitted. It compiles either way and the production starts; the failure appears later
as records that do not parse, or a host behaving as if unconfigured. That query is the check to run
before overriding any host: **if `Origin` is not `Ens.Host`, the base is doing work you need.**

**What #5478 actually enforces**, measured on `EnsLib.RecordMap.Service.FileService` — and it is not
what it is usually said to enforce:

| override | result |
|---|---|
| 3 args, correct types | compiles |
| **2 args** (`pHint` dropped), correct types | **compiles** — arity is *not* enforced |
| 3 args, `pInput As %RegisteredObject` | **fails `#5478`** — the *type* is enforced |
| 3 args, `pHint` by value not ByRef | **compiles** — ByRef is *not* enforced |

So the enforcement is on argument **types**, not on the count. You can quietly drop `pHint` and
compile clean, and then never see what the framework passed — for a file service that is where the
filename arrives. Declare the full signature, ByRef included, because nothing will tell you that
you have not.

And the protection exists only for **prebuilt** hosts: a 2-arg `OnProcessInput` override on a plain
`Ens.BusinessService` subclass compiles with no complaint at all.

- **Source.** Bank audit 2026-09-18. The row that proposed this sample, and the review correction that followed it, both said the 3-arg signature was compile-enforced; measured, the arity is not.
- **Validity.** Verified against IRIS for Health 2026.1; every row above was compiled.
- **Severity.** High — the `##super()` omission is silent, and so is a dropped `pHint`.
- **Example.** `examples/ch06_adapters/bs-recordmap-service-subclass.cls`

### 6.12 REST outbound — there is no REST adapter, and `Post` takes no URL

Four things this plugin said about calling a REST endpoint were wrong. All four measured on 2026.1.

**There is no `EnsLib.REST.OutboundAdapter`.** It does not exist. The `EnsLib.REST` package holds
`Operation`, `GenericOperation`, `Service`, `GenericService`, `GenericMessage` — and no outbound
adapter. Every REST outbound host declares the HTTP one:

| host | `ADAPTER` |
|---|---|
| `EnsLib.REST.Operation` | `EnsLib.HTTP.OutboundAdapter` |
| `EnsLib.REST.GenericOperation` | `EnsLib.HTTP.OutboundAdapter` |
| `EnsLib.HTTP.GenericOperation` | `EnsLib.HTTP.OutboundAdapter` |

So the decision is never *which adapter*; it is always that one. The decision is whether to write a
custom BO or configure the prebuilt `EnsLib.REST.Operation`.

**`Post` takes no URL.** The signature is `Post(*pHttpResponse, pFormVarNames, pData...)` — the URL
is the adapter's `URL` **setting**. The URL-taking variant is a different method,
`PostURL(pURL, *pHttpResponse, pFormVarNames, pData...)`, with the URL **first**. The form this
plugin prescribed, `Post(.resp, url, body)`, passes the URL as form-var names and posts to whatever
the setting holds.

**Narrowing the `Adapter` property buys nothing at compile time.** `..Adapter` is declared
`As Ens.Adapter` on `Ens.Host`, so member access is late-bound. Measured all four combinations —
with and without `Property Adapter As EnsLib.HTTP.OutboundAdapter`, both a real call and
`..Adapter.NoSuchMethodAtAll(…)` **compile**. Narrow it for readability and editor help; do not
treat it as a check.

**A non-2xx does fail the `%Status`.** Measured inside a running production against a missing path
on IRIS's own web server: `httpCode=404` and the returned status is an **error**. The adapter has no
property that makes a non-2xx acceptable. So the danger is not a lenient adapter — it is a caller
that **discards the status**: `Do ..Adapter.Post(…)` throws it away, the operation returns `$$$OK`,
and the message is marked Completed while the far end rejected it.

One more, from `component-map` and worth keeping: `resp.StatusCode` is multidimensional, so guard
`$IsObject` before reading it, inside the `Try`.

- **Source.** Bank audit 2026-09-18. The row proposing this sample asserted the `Post(.resp,url,body)` arity, a compile-time benefit from narrowing, and a silent non-2xx; measured, all three were wrong, and a fourth error — the nonexistent adapter class — was named in three skills.
- **Validity.** Verified against IRIS for Health 2026.1; the 404 path was executed in a running production.
- **Severity.** High — a prescribed class that does not exist, and a call form that posts to the wrong place.
- **Example.** `examples/ch06_adapters/bo-rest-outbound.cls`

### 6.13 SQL batch in one transaction — autocommit IS the transaction, and the restore is the hard part

One row per message needs no explicit transaction: let the driver's autocommit do it and let a
failure suspend the message. Several rows per message, all-or-nothing, needs the pattern below.

**Turning autocommit off is the transaction start.** There is no `StartTransaction()` — an earlier
revision of these skills prescribed one, and it fails at runtime with `<METHOD DOES NOT EXIST>`.
Measured with origins, because the origin says how portable each call is:

| call | returns | origin | |
|---|---|---|---|
| `SetAutoCommit(pAutoCommit=1)` | `%Status` | `EnsLib.SQL.Common` | portable |
| `Commit()` | `%Status` | `EnsLib.SQL.Common` | portable |
| `Rollback()` | `%Status` | `EnsLib.SQL.Common` | portable |
| `Transact(type)` | `%Status` | **`EnsLib.SQL.CommonJ`** | **JDBC only** |

`Transact` is public and real, but it comes from the JDBC common class, so the first three are the
ones that also work over ODBC.

**The leak is the whole difficulty, and it is silent.** `SetAutoCommit(1)` on the happy path only
runs if nothing jumped out first. A `Quit` inside the `Catch` — the natural thing to write — leaves
autocommit **off** on a `StayConnected` connection, so the transaction stays open and **the next
message inherits it**. That message's inserts join a transaction it knows nothing about, and whether
they land depends on what becomes of a transaction opened for someone else. Nothing reports it. The
message that caused it completed.

Three rules follow:

1. **Restore in one place every path reaches.** ObjectScript has no `finally`, so that place is
   *after* the `Try`/`Catch`, not inside either arm.
2. **Guard the restore with a flag set only after `SetAutoCommit(0)` returned OK.** Restoring a
   transaction you never started is its own bug, and on a cold adapter `SetAutoCommit` can fail while
   connecting.
3. **Do not overwrite your `%Status` with the rollback's.** The rollback's status answers "did the
   undo work" — assign it over yours and a clean rollback of a failed batch reports success. Log it
   separately: a failed batch *and* a failed undo is a worse situation than either alone.

`SetAutoCommit` connects first if the adapter is cold, so calling it inside `OnMessage` is safe.

- **Source.** Bank audit 2026-09-18: zero `TSTART`/autocommit artefacts in the bank, while the prose had been correct since the `StartTransaction` retraction.
- **Validity.** Verified against IRIS for Health 2026.1; names and origins from `%Dictionary.CompiledMethod`. The example compiles with no DSN configured.
- **Severity.** High — the failure lands on the *next* message.
- **Example.** `examples/ch06_adapters/sql-bo-batch-transaction.cls`

## 7. Error handling, retries & alerting

### 6.14 The adapter-less BO — and the discarded `%Save()` status that reports success

`business-operations` recommends this shape more strongly than any other: when the destination is a
`%Persistent` class in the same namespace, **the cleanest BO has no adapter at all**. An adapter
exists to reach outside the IRIS process; a local class is reached by `%Save()`. Routing that through
`EnsLib.SQL.OutboundAdapter` means a JDBC round trip to the database you are already inside, plus a
connection, credentials and a DSN that can be wrong.

**Three silent failure modes**, all measured on 2026.1, all of which complete the message:

| defect | what the operator sees | what the table holds |
|---|---|---|
| `Do obj.%Save()` — status discarded | message **Completed**, Event Log empty | no row |
| `OnMessage` returns `$$$OK` for an unmapped type | message **Completed** | no row |
| no missing-reference guard | message **Completed** | an **empty junk row** |

The first is one character from correct: `Set sc = obj.%Save()` and `Do obj.%Save()` both compile.
With a value that fails validation — a `PostCode` of 11 characters against `MAXLEN = 10`, which §5.15
established is refused rather than truncated — the two forms produce the **same** database outcome and
opposite reports: `#7201` and an Errored message, versus `$$$OK` and a Completed one.

The third is the quietest and the least expected. On an unset reference, `pRequest.Address` is `""`
with `$IsObject = 0`, and **reading `.Street` off it returns `""` with no error** — ObjectScript does
not raise `<INVALID OREF>` here. So an unguarded BO does not fail: it copies empty strings into a new
object, saves it, and reports success, leaving a row with every column blank.

**`%New()` on an `Ens.BusinessOperation` subclass needs a config name.** Measured:

```
##class(X).%New()                -> "", $IsObject = 0, and NO error
##class(X).%New("BO.LocalSave")  -> a live instance
```

The bank recorded this for `Ens.BusinessService` in section 5.2; it is the same for an operation. The
argument-less form hands back `""`, the next line calls a method on it, and the caller throws — which
`%UnitTest` records as a failed method with **zero failed assertions**. When the assert count is zero
beside failed methods, suspect the setup, not the subject.

- **Validity.** Verified against IRIS for Health 2026.1 — compiled and executed.
- **Severity.** High (all three modes complete the message).
- **Example.** `examples/ch06_adapters/bo-local-object-save.cls`,
  `examples/ch06_adapters/tdd-local-save-status.cls`

### 6.15 Reading an HTTP response: the three things that are not what the skills say

When the payload is not a generated SOAP proxy — a hand-rolled envelope, an unusual content type, a
legacy endpoint wanting form data — you build the request and read the response by hand. Three of the
four things commonly said about that are wrong or wrongly explained. All were measured against a
**real** `%Net.HttpResponse`, because a response built with `%New()` has `Data` that is not even a
stream.

**1. `SendFormDataArray` is called with three arguments or six, and the difference decides where the
endpoint lives.** Measured signature:

```
SendFormDataArray(*pHttpResponse, pOp, pHttpRequestIn, pFormVarNames As %String = "", &pData, pURL, …)
```

The 6-argument form passes the URL **at the call site**; the 3-argument form omits it and the adapter
uses its own `URL` setting. Both are legal, and no skill says which it is choosing. Prefer the
3-argument form — the endpoint belongs in the production, not in code. `pFormVarNames` must be `""`
for a raw body, which the 3-argument form gets right by default and the 6-argument form has to state.

**2. `Data.Rewind()` before the FIRST read is not needed.** Measured on a real response:

```
StatusCode=200   Data = %Stream.GlobalCharacter   size=445   AtEnd BEFORE any read = 0
first Read(80) without Rewind  ->  80 characters of the body
```

The adapter leaves the stream at the **start**, so a first read works and the "reads empty with
`$$$OK`" outcome does not occur. **Rewind matters for a SECOND read** — and that is the real
situation, because anything that has already inspected the body leaves the stream at the end and the
next read returns `""`. Rewind before reading anyway: it is free and it removes an ordering
dependency on whatever else touched the response.

**3. `StatusCode` needs a guard, but not because it is multidimensional.** It is
`%Library.Integer`, `MultiDimensional = False`. The real reason: when the send fails, the response
parameter comes back **unset**, and `nullResponse.StatusCode` throws `<INVALID OREF>` — naming neither
the adapter nor the endpoint. Check `$IsObject` on the response; and check it on `Data` too, since a
response with no body carries a plain value there rather than a stream.

**4. And the quiet one: SOAP and JSON booleans arrive as the strings `"true"` and `"false"`.**

```
"true"  = 1  ->  0        +"true"   ->  0
"false" = 0  ->  0        +"false"  ->  0
```

**Neither polarity survives a numeric comparison.** `If approved = 1` is false for an approved
response and `If approved = 0` is false for a declined one, and `$Select(+value: …)` takes the false
branch either way. The code reads correctly, runs without error, and is wrong for every input.
Compare to the string, case-insensitively, and accept the numeric forms another serialiser might send.

- **Validity.** Verified against IRIS for Health 2026.1 — compiled, and measured against a live response.
- **Severity.** High (the boolean trap is silent and total).
- **Example.** `examples/ch06_adapters/http-manual-envelope-bo.cls`,
  `examples/ch06_adapters/tdd-http-response-reading.cls`

### 6.16 The typed SOAP BO: the client class belongs in configuration, and what that costs

`Parameter ADAPTER = "EnsLib.SOAP.OutboundAdapter"` is the line that makes a Business Operation a SOAP
one. Extending the adapter instead yields an empty, non-functional component — CR-2, and a blocked
convention.

**There are two ways to reach the generated client, and they trade the same thing in opposite
directions.** Measured on `EnsLib.SOAP.OutboundAdapter`:

| property | type / default | |
|---|---|---|
| `WebServiceClientClass` | `%String` | a **setting** — the generated client's class name |
| `%Client` | `%SOAP.WebClient` | the instance the adapter holds — the **generic base** |
| `WebServiceURL` | `%String`, init **`"<default>"`** | the endpoint |
| `SSLCheckServerIdentity` | init `1` | on by default |
| `ResponseTimeout` | init `30` | |

1. **Hardcode it** — `##class(Pkg.WSC.Service).%New()`. You get the generated class's **typed
   methods**, checked at compile time; you also put its name in code, so the client becomes a
   deployment artefact rather than a setting.
2. **Configure it** — set `WebServiceClientClass` on the item and use `..Adapter.%Client`. The name
   lives in the production. But `%Client` is typed `%SOAP.WebClient`, so the generated operations are
   invisible to the compiler and must be reached late-bound via `$METHOD` — a misspelled operation is a
   runtime `<METHOD DOES NOT EXIST>`.

Neither is wrong; what is wrong is not knowing which you chose. `security` already documents form (2)
(`Set ..Adapter.WebServiceClientClass = "<pkg>.<GeneratedClient>"`), and `soap-bo` shows form (1)
without mentioning that the setting exists.

**`WebServiceURL` defaults to the literal string `"<default>"`.** Not empty. A guard written as
`If ..Adapter.WebServiceURL = ""` never fires.

**Narrowing `Property Adapter` buys documentation, not a check** — §6.12 measured that all four
declaration variants compile and a misspelled adapter method is a runtime error either way.

**And keep a SOAP boolean in a `%String`.** §6.15 established that `"true"` fails `= 1` and `"false"`
fails `= 0`. Typing the property `%Boolean` is worse than either: the datatype **coerces `"true"` to 0
on assignment**, so the answer is gone before any comparison runs. Keep the wire value and convert
with an explicit string test at the point of use.

- **Validity.** Verified against IRIS for Health 2026.1 — compiled, every property measured.
- **Severity.** High (the wrong superclass yields an empty component; the `%Boolean` property loses the answer).
- **Example.** `examples/ch06_adapters/soap-bo-typed-adapter.cls`,
  `examples/ch06_adapters/msg-forecast-request.cls`,
  `examples/ch06_adapters/msg-forecast-response.cls`,
  `examples/ch06_adapters/tdd-soap-bo-adapter-wiring.cls`

### 6.17 A SOAP inbound service has two deployment modes, and `EnableStandardRequests` only exists in one of them

`EnsLib.SOAP.Service` ships with an adapter, and blanking it is a deliberate mode change rather than
tidying. Measured on compiled classes:

| class | `ADAPTER` `_Default` | has `EnableStandardRequests` |
|---|---|---|
| `EnsLib.SOAP.Service` | `EnsLib.SOAP.InboundAdapter` | no |
| a service that keeps it | `EnsLib.SOAP.InboundAdapter` | no |
| a service declaring `Parameter ADAPTER;` | **empty** | no |
| `EnsLib.SOAP.InboundAdapter` | — | **yes, init 0** |
| `EnsLib.HTTP.Service` | `EnsLib.HTTP.InboundAdapter` | yes, init **1** — a different family |

So `Parameter ADAPTER;` with no value is not a no-op: it records an **empty** default, overriding the
inherited one. (The dictionary column is `_Default`. `Default` is a reserved word, and a query using it
returns zero rows with the reason only in the status.)

**No service has `EnableStandardRequests` — it is the adapter's property.** `Target="Adapter"` is what
routes the setting to the adapter instance. Which gives the two modes:

- **Adapter mode** (the default): the adapter exists, so `Target="Adapter" EnableStandardRequests` has
  somewhere to land. Its default is **0**, so leaving it unset fails the **first** call with
  `<Ens>ErrSOAPNotEnabled: Adapter Setting EnableStandardRequests is not set`.
- **Direct / CSP mode** (`Parameter ADAPTER;` blank): there is no adapter instance, so the setting
  cannot be applied at all — and the production item's **Name must equal the FQCN of the web-service
  class**, or URL dispatch cannot resolve the WSDL. That is the one documented exception to the
  `Tipo.Name` item convention, and the cost of getting it wrong is an endpoint that 404s with nothing
  in the Event Log.

`EnsLib.SOAP.Service` extends `Ens.Helper.Service.SyncResponseHandler.HTTP, Ens.BusinessService,
%SOAP.WebService` — **not** `EnsLib.HTTP.Service` — so it inherits no Host copy of the setting. For
SOAP the target is unambiguous; the Host variant belongs to the HTTP/REST family and is a different
decision, not an alternative placement.

**The failure is loud but misdirecting, not silent.** `<Ens>ErrSOAPNotEnabled` names the **setting**
and not the **target**, so the natural next move is to set the same thing again on the Host — which the
Portal accepts without complaint and which changes nothing. The cost is the round trip.

- **Validity.** Verified against IRIS for Health 2026.1 — compiled, both modes measured.
- **Severity.** High (mandatory in one mode, unsettable in the other, and the error points at the wrong half).
- **Example.** `examples/ch06_adapters/soap-inbound-adapter-service.cls`,
  `examples/ch06_adapters/production-soap-inbound.cls`,
  `examples/ch06_adapters/tdd-soap-inbound-targets.cls`

### 7.1 Alert circuit — the canonical pattern

In every Business Host of the production, enable “Send Alert on Error” (the setting is `AlertOnError`). The exception (always) is the Ens.Alert circuit itself: **Ens.Alert and the BO that sends the alert must have this checkbox DISABLED** to avoid infinite loops.

Canonical wiring:

- `Ens.Alert` implemented as `EnsLib.MsgRouter.RoutingEngine`.
- `EnsLib.EMail.AlertOperation` BO sends `Ens.AlertRequest` messages by email to a distribution list.
- A **filter routing rule** dedupes alerts to avoid mailbox saturation (see §7.2 for the FunctionSet).

- **Validity.** Still valid.
- **Severity.** High.
- **Example.** `examples/ch07_alerting/production-alert-circuit.cls`

### 7.2 Alert deduplication FunctionSet (verbatim)

```objectscript
Class Demo.FilterAlerts.FunctionSet Extends Ens.Rule.FunctionSet [ LegacyInstanceContext, Not ProcedureBlock ] {

/// Returns true if (SourceConfigName, ErrorMessage) was already reported within Interval seconds today.
ClassMethod AlreadyReportedErr(SourceConfigName, ErrorMessage, Interval = 60) As %Boolean {
    set datetime=$H, day=+datetime, seconds=$p(datetime,",",2)
    kill ^FilterAlerts("Err",day-1)  // Purge previous day
    if $data(^FilterAlerts("Err",day,seconds\Interval,$extract(ErrorMessage,1,200))) {
        quit 1
    } else {
        set ^FilterAlerts("Err",day,seconds\Interval,$extract(ErrorMessage,1,200))=""
    }
    quit 0
}

/// Returns true if any alert was already produced for this Ensemble session today.
ClassMethod AlreadyReportedPerSession() As %Boolean {
    set SessionId=%Ensemble("SessionId"), day=+$H
    kill ^FilterAlerts("Session",day-1)
    if ($data(^FilterAlerts("Session",day,SessionId))) {
        quit 1
    } else {
        set ^FilterAlerts("Session",day,SessionId)=""
    }
    quit 0
}
}
```

Use as routing-rule guards:

```
when AlreadyReportedErr(SourceConfigName, ErrorMessage, 60) → skip
```

What this protects against (both real, repeatedly observed):

1. A BP and a BO in the same session both raise an alert → duplicate email.
2. A failing BO retries every N seconds and emits an alert each retry → mailbox flood.

- **Validity.** Still valid; portable function-set.
- **Severity.** High.
- **Example.** `examples/ch07_alerting/alert-dedup-functionset.cls`

### 7.3 Production-component settings to always check on a BO

| Setting | Recommended value | Why |
|---|---|---|
| Send Alert on Error (`AlertOnError`) | ✔ (everything except Ens.Alert + Email AlertOperation) | as §7.1 |
| Alert on Queue Wait (`QueueWaitAlert`) | 30 s | catches messages piling up when downstream is slow |
| Reply Code Actions (`ReplyCodeActions`) | review per-host | HL7 BO defaults are correct; non-HL7 BO defaults often are not |
| Failure Timeout | finite (NEVER `-1`) | infinite retries pile up forever (§1.8) |

- **Severity.** Medium.

### 7.4 Testing the alert circuit without an SMTP server

The documented way to check §7.1's circuit is a six-step manual procedure needing an SMTP server, a
real mailbox and a person to look in it. It gets run once, at go-live. After that, **a dedup guard
that suppresses every alert is indistinguishable from a production with nothing to alert about** —
there is no error, no queue, and no email, which is also what success looks like.

The circuit is testable end to end with no network at all: replace the ordinary host with an
operation that fails on demand, and the `EnsLib.EMail.AlertOperation` with one that records what it
received. Both ends then keep a receipt, and §7.1's claims become assertions.

**`AlertOnError` acts on the `%Status` that `OnMessage` RETURNS.** Measured: a message whose handler
returns `$$$ERROR` produces one `Ens.AlertRequest`, which travels through `Ens.Alert` and the dedup
rule and arrives carrying the returned reason —
`ERROR #5001: FailOnDemand was asked to fail: FAIL please`. A successful message produces **none**
(attempts 1, alerts 0). A `Throw` also alerts, but through the framework's system-error path, so the
Event Log names the exception instead of your reason; return the status.

**The dedup key, measured exactly, including the part that surprises people:**

| call | result | |
|---|---|---|
| `AlreadyReportedErr("BO.X","boom",60)` | **0** | first report |
| the same again | **1** | same bucket, same text |
| `AlreadyReportedErr("BO.X","different",60)` | **0** | the positive control: the key really is consulted |
| `AlreadyReportedErr("BO.OTHER","boom",60)` | **1** | **`SourceConfigName` is accepted and is NOT part of the key** |

That last row is §7.2's deliberate trade: keying on the error text alone is what makes a BP and a BO
reporting the *same* text dedupe against each other, which is failure mode 1. It also means one host's
alert suppresses another's. Add `SourceConfigName` to the subscripts only if you want one alert per host.

**`AlreadyReportedPerSession()` outside a business-host process.** `%Ensemble("SessionId")` exists only
inside one. The §7.2 verbatim form references it bare, and measured, `Set s = %Ensemble("SessionId")`
raises **`<UNDEFINED>`** — which surfaces as a rule-evaluation error and **loses the alert**. Reading it
with `$get` and returning 0 ("not reported yet, let it through") is the difference between a rule that
degrades safely and one that drops alerts when called from a terminal or a test. Inside a session:
first 0, second 1, and a different session 0.

**The purge is `day-1` in the verbatim version, and that is a leak.**
`kill ^FilterAlerts(kind, day-1)` only ever reaches yesterday, so every day on which no alert is
evaluated leaks its subtree for ever — after a quiet weekend, Friday's and Saturday's buckets are never
revisited. Walking `$order` from the start and killing everything older than today fixes it. Measured:
with day−5 and day−1 both planted, one call removes **both** and leaves today's.

**One thing not to try to assert end to end.** The key includes `seconds\Interval`, so two alerts that
straddle a minute boundary land in different buckets and are both forwarded — correctly. Counting
alerts out of a running production to prove deduplication therefore fails roughly twice an hour for a
reason that is not a defect. Assert the arithmetic against the FunctionSet, where it is exact, and use
the production to assert that the circuit fires and carries the right text.

- **Source.** Verified against IRIS for Health Community 2026.1, 2026-09-18: every value by probe
  against a started production.
- **Validity.** Still valid.
- **Severity.** High — the failure mode of every guard in this chapter is silence.
- **Example.** `examples/ch07_alerting/tdd-alert-dedup.cls`,
  `examples/ch07_alerting/bo-fail-on-demand.cls`,
  `examples/ch07_alerting/bo-alert-recorder.cls`,
  `examples/ch07_alerting/rul-alert-dedup-fixture.cls`,
  `examples/ch07_alerting/production-alert-dedup-fixture.cls`

---

### 6.22 A custom host's target setting: type it `Ens.DataType.ConfigName`, and send to one name

Production Configuration draws an item's connections from its class's `OnGetConnections()`. The
default in `Ens.Host` covers only properties typed `Ens.DataType.ConfigName` (or a subclass), plus
`Ens.Alert` when `AlertOnError` is set. A custom host with `TargetConfigNames As %String` therefore
routes correctly and is drawn connected to nothing. No test or log reports it.

```objectscript
Parameter SETTINGS = "TargetConfigNames:Basic:selector?context={Ens.ContextSearch/ProductionItems?targets=1&productionName=@productionId}";
Property TargetConfigNames As Ens.DataType.ConfigName(MAXLEN = 1000);
```

Measured with `EnsPortal.Utils.ItemLineConnections()`, target `BO.A, BO.B`, `AlertOnError=1`:

| Property | Connections |
|---|---|
| `%String` | `Ens.Alert` |
| `Ens.DataType.ConfigName` | `BO.A`, `BO.B`, `Ens.Alert` |
| `%String` plus a hand-written `OnGetConnections()` | `BO.A`, `BO.B`, `Ens.Alert` |

The type alone is enough, so do not write the override. The prebuilt `EnsLib` services type the
property `%String` and do carry the override; copying their property without it is how the
connection gets lost. The same rule holds for a custom BP or BO with a target setting.

**The diagram accepts a list; the send does not.** `SendRequestAsync()` and `SendRequestSync()` take
one name. With `BO.A,BO.B` the send returns `<Ens>ErrBusinessDispatchNameNotRegistered: Business
dispatch name 'BO.A,BO.B' is not registered to run`, whichever type the property has. The prebuilt
services loop over the list themselves. So the selector above leaves out EnsLib's `multiSelect=1`:
fan-out belongs in the router.

- **Source.** Issue #456, seen on four custom services in one production. Table and dispatch error
  measured on IRIS for Health 2026.1. **Validity.** Still valid. **Severity.** Medium.
- **Example.** `examples/ch06_adapters/tdd-bs-target-connections.cls`

### 6.21 Driving `EnsLib.SQL.OutboundAdapter` headless: give it a `BusinessHost`, then `OnInit()`

To check a DSN, a credential set or a driver before any interop item exists — or to verify a SQL BO's
statements from a test — you can build the adapter directly. **It needs a host object, and nothing says
so.** Inside a production the Business Operation sets `..BusinessHost` on its adapter; built by hand it is
empty, and the adapter dereferences it in three places, each crash naming a different frame and none
naming the host:

| call, no host | what you get |
|---|---|
| `OnInit()` | **raises** `<INVALID OREF>` at `initAdapterJG+2^EnsLib.JavaGateway.Common.1` — the line is `..BusinessHost.%GetParameter("LOGCONNECTIONS")` |
| `Connect()` on a DSN that **works** | a status saying the connect **failed**: `<Ens>ErrOutConnectException` / `ErrOutConnectFailed` wrapping `<SUBSCRIPT> ConnectedSet+3^EnsLib.SQL.Common.1` — the connection opened, then the job-monitor update keyed on `..BusinessHost.%ConfigName` crashed |
| `ExecuteQuery` after that | `<INVALID OREF> Prepare+1^EnsLib.SQL.CommonJ.1` |

The second row is the expensive one: **a working DSN is reported as a failed one**, so the developer goes
off to debug a connection that is fine. Measured on 2026.2 against a working ODBC DSN and a working JDBC
DSN (IRIS as its own target), one fresh process per cell:

| | no host | host set |
|---|---|---|
| ODBC `OnInit()` → query | raises `initAdapterJG+2` | rows returned |
| ODBC `Connect()` → query | "connect failed" (`ConnectedSet+3`) | rows returned |
| JDBC `OnInit()` → query | raises `initAdapterJG+2` | rows returned |
| JDBC `Connect()` only | "connect failed" (`OnConnectProxy+2`) | the **same** — JDBC needs `OnInit()` |

**The host.** Anything that answers `%GetParameter` and `%ConfigName`. `%New()` on a host class with **no
argument returns `""`** — pass a config name: `##class(Ens.BusinessProcess).%New("SqlProbe")`, or the BO's
own class with its item name, `##class(Pkg.BO.X).%New("BO.X")`. Both measured; the item need not exist.
`##class(Ens.Host).GetShadowInstance("<item>")` also works, but only while a production containing that
item is running.

**The order**: settings → `BusinessHost` → `OnInit()` → `Connect()` or the statements → `Kill rs` →
`Do ..Disconnect()`. `OnInit()` is required for JDBC — it is what creates the Java gateway object — and
harmless for ODBC. **It returns `$$$OK` even on a dead DSN**: with `StayConnected = -1` it tries to connect
and only logs a warning, so a probe must check `Connect()`'s status, not `OnInit()`'s.

**`JGService` for a `jdbc:` DSN, headless.** It may name the External Language Server itself
(`%JDBC Server`): `initJG` tries `$system.external.serverExists(JGService)` first, and then needs **no
production** — measured, rows returned with none running. Naming a production item (`Util.JDBCGateway`)
needs that production **running**; stopped, `OnInit()` returns `No Config Item found for
'Util.JDBCGateway' in Production '…'`. That production name is the last *configured* one, read from
config — not evidence that anything is up. A production BO still names the item (ESQL §3.1).

**The DSN text alone picks the driver stack**, measured:

| `DSN` | route | failure when unconfigured |
|---|---|---|
| `PlainName` | ODBC | `#6022 Gateway failed: SQLConnect` … `SQLState (IM002)` *Data source name not found* |
| `jdbc:x://h/d` | JDBC | `Unable to connect with empty JDBCDriver setting value` |

**`DSN = "FHIRTEST"` does not mean "the local namespace"** — it means an ODBC DSN of that name.

**`Disconnect` is void.** `Do ..Disconnect()` is safe even unconnected; `Set tSC = ..Disconnect()` raises
`<COMMAND>` (`ReturnType` is empty, while `Connect` and `ExecuteQuery` return `%Library.Status` — §6.20 on
why nothing catches it at compile time). **Do not read a result set after `Disconnect()`**: `rs.Next()`
then raises `<INVALID OREF> Fetch+2^EnsLib.SQL.CommonJ.1`. Kill it first. A `DropStatement+2^EnsLib.SQL.CommonJ.1` raise on
`Kill rs` (8 times in #450) means a connection still flagged open whose Java proxy is gone. On 2026.2 no
`Kill`/`Disconnect` order reproduces it — the result set's destructor checks `Connected` first — only
clearing the proxy by hand does. Killing the result set before `Disconnect()` costs nothing on any version.

**Why the 2026.1 version of this section said the opposite** ("`Connect()` is the entry point, `OnInit()`
is a trap"): every arm was measured on a DSN that **failed**, where `Connect()` returns before
`ConnectedSet`, and no arm set a host — so the raise was blamed on an empty `JGService`. A `JGService`
naming an unresolvable item returns a status only because `initJG` fails before the host is reached. A
classroom cohort then met it at scale (#450): 24 `initAdapterJG` raises across 16 students, 15 of 20
adapter-direct JDBC attempts failed, and the 2 that worked were the ones that set a host.

- **Source.** Verified against IRIS for Health Community 2026.2 (Build 221U), 2026-12-17: both stacks
  against working DSNs, the host × entry-point matrix above, `JGService` as ELS name and as item with the
  production stopped and running, result-set and `Disconnect` orderings. Adapter source read for each frame.
- **Validity.** Still valid. Corrects the 2026.1 version.
- **Severity.** High — without a host, a working connection is reported as a failed one.
- **Example.** `examples/ch06_adapters/sql-adapter-headless-probe.cls`,
  `examples/ch06_adapters/tdd-sql-adapter-headless.cls`

### 6.20 `%SOAP.WSDL.Reader.Process`: the measured signature, and why a typed `#Dim` is not a gate

`soap-bo` records the signature with "Verified on IRIS-for-Health 2026.1". A version-pinned claim in
prose needs something holding it in place. The obvious candidate does not work.

**A typed `#Dim` gates nothing at compile time.** Six variants, each compiled with
`$System.OBJ.Compile`:

| call | result |
|---|---|
| typed `#Dim`, correct arity | compiles clean |
| typed `#Dim`, **five** arguments | **compiles clean** — no arity check |
| typed `#Dim`, **method that does not exist** | **compiles clean** — no existence check |
| untyped variable, five arguments | compiles clean |
| untyped variable, method that does not exist | compiles clean |
| `Process` called as `##class(...).Process(...)` | **compiles clean**, despite `ClassMethod = 0` |

ObjectScript resolves instance-method calls at run time, so a declared type is **documentation, not a
contract**. Six ways to get the call wrong, none caught by the compiler. Keep writing the `#Dim` — it
tells the next reader what the variable is — but do not mistake it for a check. What pins an external
API is a test that **reads the formal spec** and **calls the thing**; `tdd-wsdl-reader-signature.cls`
does both.

**The signature**, read from `%Dictionary.CompiledMethod`:

```
Process(pLocationURL As %String,
        pPackage As %String = "",
        pTest As %Boolean = 0,
        schemaReader As %XML.Utils.SchemaReader = "") As %Status      [ instance method ]
```

The fourth parameter **is** typed — `soap-bo` recorded it as a bare `schemaReader = ""`, now corrected.

**`pLocationURL` accepts a local file path, not only a URL.** Measured: `Process("/tmp/x.wsdl", "Pkg")`
returned `$$$OK` and generated the classes. That is what makes this pattern testable with nothing
reachable — the oracle keeps a WSDL in an XData block, writes it to a temp file and reads it back.

**What it generates**, measured on a one-operation WSDL, as a differential between the two flag values:

| `MakeBusinessOperation` | generated | extends |
|---|---|---|
| 0 and 1 | `<Pkg>.<Svc>Soap` | `%SOAP.WebClient` |
| 0 and 1 | `<Pkg>.<Svc>Soap.<Op>` | `%SOAP.ProxyDescriptor` |
| 1 only | `<Pkg>.BusOp.<Svc>Soap` | `Ens.BusinessOperation` |
| 1 only | `<Pkg>.BusOp.<Op>Request` | `Ens.Request` |
| 1 only | `<Pkg>.BusOp.<Op>Response` | `Ens.Response` |

So the count to expect is **operations + 1** with the flag off, and **+3 per operation's trio** with it
on — and the interop classes land in a **`BusOp` sub-package**, one level below the client, which none of
the skills stated. The Reader's own default for the flag is **0**, which yields the proxy client and
nothing else; inside an interop project you almost always want 1.

- **Source.** Verified against IRIS for Health Community 2026.1, 2026-09-19: the formal spec read from
  the dictionary, six compile variants, and two generations run from a local file and diffed.
- **Validity.** Still valid.
- **Severity.** Medium — every wrong spelling of the call compiles, so the failure is deferred to the
  first run.
- **Example.** `examples/ch06_adapters/soap-wsdl-reader-generate.cls`,
  `examples/ch06_adapters/tdd-wsdl-reader-signature.cls`

### 6.19 HTTP Basic on an inbound SOAP service: `OnPreWebMethod` denies by raising a fault, never by returning a status

`business-services` offers `OnPreWebMethod()` as the place to put Basic auth when it must live in IRIS.
The callback is the right one. **The way it is naturally written authenticates nothing.**

Five spellings of the same guard, one SOAP POST each against a live endpoint, with counters incremented
inside `OnPreWebMethod` (`pre`) and inside the web method body (`body`):

| `OnPreWebMethod` body | HTTP | `pre` | `body` | outcome |
|---|---|---|---|---|
| `As %Status`, `Quit $$$OK` | 200 | 1 | 1 | allowed, as intended |
| `As %Status`, `Quit $$$ERROR(...)` | **200** | 1 | **1** | **allowed anyway** |
| `As %Status`, no `Quit` at all | **200** | 1 | **1** | **allowed anyway** |
| no return type, `Do ..ReturnFault(..MakeFault(...))` | 500 | 1 | 0 | denied, faultstring is yours |
| no return type, `Throw ...` | 500 | 1 | 0 | denied, faultstring is `Server Application Error` |

Two of the five fail open, and they are the two a developer writes first — the skill's own fence was the
third row, with no `Quit` in it. Use `..ReturnFault(..MakeFault($$$FAULTServer, "..."))`: `Throw` also
stops the call but replaces your message with a generic one, costing the caller the reason.

**The dictionary said so before any of this was measured, and that is the transferable part.** All
**52** `OnPreWebMethod` methods on the instance — `%SOAP.WebService`, `EnsLib.SOAP.Service` and 50
others — declare **no return type**. A callback whose every platform implementation declares none is
telling you its return value is not read. Declaring `As %Status` on your override does not create a
contract; it only makes the discarded value look consulted. (In the dictionary an undeclared return
type is stored as **NULL**, so `WHERE ReturnType = ''` finds none of them and a naive count reports all
52 as typed.)

**No adapter is involved.** `business-services` states the pattern "requires `EnsLib.SOAP.InboundAdapter`".
It does not: `OnPreWebMethod` comes from `%SOAP.WebService`, which `EnsLib.SOAP.Service` extends, and the
callback fires with the adapter blanked. The false prerequisite would send a reader to add an adapter
they do not need — and per §6.17, adding one changes the deployment mode.

Three preconditions decide whether the guard runs at all, and each one fails in a way that resembles the
guard working:

| precondition | if wrong | why it misleads |
|---|---|---|
| a production is running | `<Ens>ErrProductionNotRunning`, surfaced as `Server Application Error`, `pre=0` | a stopped production refuses *everything* |
| the item is named after the **class** | `<Ens>ErrBusinessDispatchNameNotRegistered`, `pre=0` | items are `<Tipo>.<Name>` everywhere else in interop |
| the web app does **not** require auth | `wsse:FailedAuthentication`, `pre=0` | looks like your credential check rejecting the call |

That second row is the one worth remembering: a direct-mode SOAP service is reached through its class, so
the CSP dispatcher resolves the config item by class name. It is the only place in interop where an item
named `<Tipo>.<Name>` is wrong. The same class still sends to ordinary `<Tipo>.<Name>` targets.

The third needs care. On an application with `AutheEnabled = 32`, Basic credentials authenticate a **WSDL
GET** but the same credentials on a **SOAP POST** are refused before this method runs. Measured, one app,
one credential pair:

| credential carrier | HTTP | reached `OnPreWebMethod`? | `HTTP_AUTHORIZATION` |
|---|---|---|---|
| `Authorization: Basic` | 500 | no | never read |
| WS-Security UsernameToken | 200 | yes | ABSENT |
| both together | 200 | yes | **PRESENT** |
| neither | 500 | no | never read |

So `%request.CgiEnvs("HTTP_AUTHORIZATION")` *is* readable here — but on a password-protected application
the request only arrives if it already authenticated another way, which makes "authenticate in
`OnPreWebMethod`" circular. Put this guard on an application that does not require authentication, so
that IRIS lets the request through and this method is the thing deciding.

- **Not verified, stated as such.** The unauthenticated configuration (`AutheEnabled = 64`) could not be
  exercised: the measuring instance's `UnknownUser` holds **no roles**, so every request returned a
  generic `SOAP-ENV:Server` error with `pre=0`. That is a property of that instance, not of IRIS. Confirm
  on your own instance that an anonymous request reaches the method, and grant `UnknownUser` only the
  namespace access it needs.
- **Source.** Verified against IRIS for Health Community 2026.1, 2026-09-19: five guard variants and
  three credential carriers posted to a live endpoint on a throwaway web application, then reproduced as
  a running suite whose mutations reopen the hole on demand.
- **Validity.** Still valid.
- **Severity.** CRITICAL — the natural spelling authenticates nothing while looking correct.
- **Example.** `examples/ch06_adapters/soap-inbound-onprewebmethod-auth.cls`,
  `examples/ch06_adapters/production-soap-authguard.cls`,
  `examples/ch06_adapters/tdd-soap-onprewebmethod-deny.cls`

### 6.18 Resolving a path from a Setting: the class that compiles and the value that escapes

CR-10 (`conformance-review/SKILL.md:144`) tells you to move a hardcoded path into a Setting, or resolve
it at run time with `##class(%Library.File).ManagerDirectory()` / `.TempFilename("csv")` /
`$SYSTEM.Util.InstallDirectory()`, and adds the parenthetical "note: `InstallDirectory` is on
`%SYSTEM.Util`, **not** on `%Library.File`". That note is right, it is the **only** line in the plugin
that says so, and a parenthesis is not enough — because the wrong spelling **compiles**:

```
##class(%Library.File).InstallDirectory()     compiles CLEAN
                                             -> <METHOD DOES NOT EXIST> at run time
```

Measured both halves. Tier 2, and any CI that only compiles, passes a class that cannot run. Stronger
than CR-10's claim, and what makes it safe to rely on: `InstallDirectory` exists on `%SYSTEM.Util` and
on **no other class in the instance**.

**The part CR-10 does not mention is the one that loses data.** Once the path is a Setting, an operator
owns its value, and `NormalizeFilename` treats an absolute value as authoritative — it discards the
base. Measured against `InstallDirectory()` = `/usr/irissys/`:

| Setting value | `NormalizeFilename(value, base)` | `base_value` (naive concat) |
|---|---|---|
| `mgr/` | `/usr/irissys/mgr` | `/usr/irissys/mgr/` |
| `csp/../mgr` | `/usr/irissys/mgr` | `/usr/irissys/csp/../mgr` |
| `/abs/path` | **`/abs/path`** — escapes | `/usr/irissys//abs/path` — nonsense |
| `../etc` | **`/usr/etc`** — escapes | `/usr/irissys/../etc` |

Three conclusions. `NormalizeFilename` is the right API: it resolves `..` and absorbs the duplicate
separator that `InstallDirectory`'s trailing `/` otherwise creates. **Concatenation is wrong in every
row** — and wrong in a way that only shows up for some values, which is how it survives a smoke test.
And **a Setting an operator can edit can point anywhere on the filesystem**, by two different routes
(an absolute value, or enough `..`), so a component that means "somewhere under the install tree" has
to enforce that rather than assume it.

The containment test is a prefix comparison between the **normalised** path and the **normalised** base.
Normalise both: `InstallDirectory()` carries a trailing separator on this platform and that is
guaranteed nowhere, so comparing a normalised path against a raw base is ill-defined. It is a real
containment check and not a string trick — measured, an escaped path does **not** text-prefix the base
once normalised (`../etc` becomes `/usr/etc`).

Finally, keep "the Setting is empty", "it resolves outside the tree" and "the directory does not
exist" as three different errors. They have three different fixes — a configuration edit, a policy
decision, and a filesystem change — and one generic "bad path" makes the operator guess.

- **Source.** Verified against IRIS for Health Community 2026.1, 2026-09-18: the compile-then-fail
  behaviour, the owner of `InstallDirectory`, and every row of the table by probe.
- **Validity.** Still valid.
- **Severity.** High — one half compiles clean and dies at run time; the other half silently leaves the
  install tree.
- **Example.** `examples/ch06_adapters/path-from-setting-and-runtime.cls`,
  `examples/ch06_adapters/tdd-path-from-setting.cls`

## 9. Deployment, source control & CI/CD

### 9.1 The home-grown deploy tool: `IRIS-Interop-Deployment`

Out of the box, IRIS keeps Site Default Settings separate per environment, which makes exporting from DEV→PROD lose those values. Either document them by hand, or use a tool. The tool used at multiple sites: `https://github.com/PYDuquesnoy/IRIS-Interop-Deployment` (open-source, **not** InterSystems-supported). It evolved across several customer projects (2017+) into the open-source `PYDuquesnoy/IRIS-Interop-Deployment`.

Key behaviours:

- Stores per-environment values in `InteropTools_CFG.ConfigurationSites` table, with columns `ValueDEV / ValueDEVLOCAL / ValuePRE / ValuePROD`.
- Triggers on `Ens.Config.DefaultSettings` keep that table in sync — **requires `ENSLIB` to be RW** during install.
- Export: `InteropTools.Deploy.Export("CAT1,CAT2", "<dir>")` produces 4 files: `.xml` (classes), `.prd` (production cfg), `.sit` (site cfg), `.vxm` (virtual docs).
- Import auto-backups, imports, recompiles, restarts production, prints rollback command (`InteropTools.Deploy.Restore(<path>)`).

**`DEVLOCAL` site-import behaviour:** when the deploy tool imports into a namespace flagged `Site = DEVLOCAL`, it does NOT load classes nor modify the running production; it only syncs the Site Configuration values from DEV. A developer working locally on uncommitted changes shouldn't have those overwritten by an incoming deploy — but their config still gets refreshed.

- **Validity.** Still valid.
- **Severity.** Medium.

### 9.2 Git source control on a shared dev IRIS — three Windows gotchas

When using `git-source-control` (ZPM) on Windows where IRIS runs as a service:

#### 9.2.1 CVE-2022-24765 (`fatal: unsafe repository`)

git ≥ 2.35 verifies the repo owner matches the running user. IRIS-as-LocalSystem hits this. Three fixes:

1. Run the IRIS service as the `Intersystems` (or domain) user instead of LocalSystem.
2. `chown` (Windows owner) the repo to the same user.
3. `git config --global --add safe.directory <path>` for whichever user runs IRIS. **Don't forget the trailing `/` on the path** for some git versions.

#### 9.2.2 ZPM install paradox

`zpm install` works only when IRIS is started as LocalSystem (uses `$ZU(-1)` which fails for non-system users). After install, you can switch service user. Document this dance — it's non-obvious.

- **Severity.** Medium.

### 9.3 HL7 schemas — manual export to source control required

Custom HL7 schemas edited in the portal are NOT auto-exported. Manually `Export` to the SVN/git root after each edit (see also §2.2).

- **Severity.** High (silent loss-of-work risk).

### 9.4 Customer + vendor share git for migration projects

When customer and vendor work in parallel during a migration: vendor uses Git in a dedicated namespace (`PROD-MIG`); customer feeds their concurrent production-base changes (in original `PROD`) to the migration team as Ensemble XML exports. Vendor merges these into the migration namespace alongside the migration work.

- **Why.** Customer can't freeze production-base changes during a multi-month migration; without explicit sync mechanism, the migration namespace drifts and is unmergeable at cutover.
- **Severity.** Medium.

---

## 11. Security

### 11.1 SAML 2.0 — native `%SAML` charset bug (2017–2019)

Native Ensemble `%SAML.Assertion`-generated SAML 2.0 assertions are rejected by a partner SOAP platform with a SOAP fault from the partner platform (in effect: “Error validating the SAML ticket — the SAML ticket signature is not valid”) whenever the assertion contains any non-Latin-1 character (any character whose value differs between Latin-1 and UTF-8). Latin-1-only assertions validate successfully.

Confirmed by independent third-party validators: same cert, same XML structure — only difference is a non-ASCII char (e.g. corrupted euro sign `â¬` in a NameID) → bad hash & signature.

**Workaround in 2017–2019:** generate the SAML assertion via external Java code (a partner-supplied module, or a custom JAR called via JavaGateway).

**Permanent fix (2019+):** use the public `intersystems-ib/SAML-COS` ObjectScript implementation — built specifically to address this issue.

Affected sites: multiple production sites, as documented in a vendor support report.

- **Validity.** **Resolved by `intersystems-ib/SAML-COS`** — verify against current IRIS native `%SAML` if not using SAML-COS.
- **Severity.** High.

### 11.2 SAML 2.0 — assertion must be self-contained

When sending a SAML 2.0 assertion as a SOAP `wsse:Security` header, the assertion must declare ALL its own XML namespaces and prefixes. Once the receiver extracts it from the SOAP envelope, it is processed by a separate module that does not see the parent envelope's `xmlns:` declarations. Generating the SAML inside the SOAP-envelope-aware code path produces an assertion whose signature breaks once standalone.

- **Validity.** Still valid (constraint applies to SAML 1.1 too).
- **Severity.** High.

### 11.3 SAML 2.0 — attaching a custom security header to a generated SOAP BO

```objectscript
Set ..Adapter.WebServiceClientClass = "Demo.WSxxx.WSxxx"

///<initials>+: Instantiate the Web Service Client to attach a SAML Header
set ..Adapter.%Client = $classmethod(..Adapter.WebServiceClientClass, "%New")
set tSC = ..GenSecurityHeader(pRequest.atributosSAML, .tHeader)
Quit:$$$ISERR(tSC) tSC
set ..Adapter.%Client.SecurityOut = tHeader
///<initials>-

Set tSC = ..Adapter.InvokeMethod("methodName", .tResponse, ...)
```

The BO sets a `SAMLCredentials` setting (alias of an X509 credentials configuration in IRIS) so the cert used to sign the SAML can be changed per-environment without code change.

- **Severity.** High.
- **Example.** `examples/ch11_security/saml2-custom-security-header.cls`

### 11.4 SAML 1.1 — `SAML11.*` package for a legacy e-prescription gateway

Some legacy e-prescription gateways require SAML 1.1 in the SOAP header. Native Ensemble `%SAML` is 2.0-only. `SAML11.*` was built by copying `%SAML` and adapting:

- Namespace `urn:oasis:names:tc:SAML:1.0:assertion`
- `AssertionID` instead of `ID`
- `MajorVersion` / `MinorVersion` instead of `Version`
- `Issuer` is a string attribute, not a `NameID` element
- Subject moves into the StatementList
- `%XML.Security.Signature` cloned to `SAML11.XML.Security.Signature` so `GetNodeById` matches `AssertionID` instead of `ID`
- **GUID-style AssertionIDs are rejected by some partner platforms**; use a fixed-format ID like `_23f8a4ad91cd56ff7715912dd6ab072f`
- In `SAML11.AttributeValue`, suppress the `xsi:type` attribute (emitting it triggers a 1.1 validation error)

Canonical published version: `intersystems-ib/SAML11-COS`.

- **Severity.** High.

### 11.5 OAuth 2.0 + LDAP server-side broker pattern

Use IRIS as an OAuth 2.0 broker between a third-party SaaS app and on-premise Active Directory. Configure the OAuth 2.0 Server in Portal (`System Administration / Security / OAuth 2.0 / Server`) with grant type `Authorization Code Grant`. Set the customisation namespace and supply two custom subclasses:

- `OAuth2.Server.Authenticate` — login UI customisation (logo, skip `DisplayPermissions` by using `btnAccept` instead of `btnLogin`)
- `OAuth2.Server.ValidateLDAP` — credential check via `%SYS.LDAP` (copy of `^LDAP.MAC` example1: bind anonymously → switch to TLS → bind as admin → look up UserDN by `sAMAccountname` → re-bind with user's password → cleanup)

**HAProxy URL routing.** Ensemble exposes its OAuth endpoints under `/<csp-app>/oauth2/...` (e.g. `/demoapp/oauth2`). When fronted by HAProxy with a different external path (`/dev/oauth2`), add an HAProxy rule that maps `/dev/oauth2` → `/demoapp/oauth2`.

**`OAuth2.Server.Client.ValidateRedirectURL` may need patching** when the redirect URI host is constrained externally.

**Smoke test.** Verify the OAuth server reachable via `<server>/<csp-app>/oauth2/.well-known/openid-configuration` (OIDC discovery endpoint).

**Subclass `%OAuth2.Server.Validate`; do not copy it.** Measured on 2026.1, against the copy the
worked example replaced in v1.35.0:

- **Inherit `SupportedClaims`.** The vendor returns six claims (`preferred_username`, `email`,
  `email_verified`, `name`, `phone_number`, `phone_number_verified`). The copy overrode it with
  `quit ""` — measured 6 → 0. Nothing in a copy tells you that you have taken over a method you did
  not mean to change.
- **Inherit `ValidateClient`.** Its vendor body is exactly `Set sc=$$$OK` / `Quit 1`, so copying it
  changes no behaviour; it only transfers the obligation to re-diff it on every upgrade. Note what
  the default means: this hook accepts every client, because client authentication is done against
  the client secret in the server configuration and not here.
- **Copy the signature from the running dictionary, not from a sample.** `ValidateUser` takes six
  formals — `username, password, scope, properties, *sc, *use2fa`. A five-formal override (the
  pre-`use2fa` shape) compiles clean as a subclass, raises nothing when the server calls it with six
  arguments, and returns a plausible boolean; the only consequence is that two-factor can never be
  requested, with no error anywhere.
- **Never fall back to `##super()` on an LDAP failure.** The inherited implementation authenticates
  against the local IRIS user database, so a directory outage would silently re-enable local
  accounts. Fail closed.
- **Reject an empty password explicitly.** An LDAP simple bind with an empty password is an
  *anonymous* bind and returns success, so without the guard every existing username authenticates
  with no password. The inherited code treats `password=""` as "already authenticated in this
  session" — safe for a local comparison, unsafe for a bind. Do not port that convention down.
- **`$$$LDAPSUCCESS` is `0`**, so `If tErr` is the error test. `Include %syLDAP` alone resolves it
  along with `$$$LDAPSCOPESUBTREE` (2), `$$$LDAPPORT` (389) and `$$$LDAPOPTXTLSCACERTFILE` (24578).
- **Two namespaces.** The server configuration is a `%SYS`-only object — from an application
  namespace `OAuth2.Server.Configuration` is not visible — while the validate class must be compiled
  into the customisation namespace the configuration names. Compiling it in the wrong one is the
  standard cause of "my `ValidateUserClass` is never called".

- **Validity.** Still valid.
- **Severity.** High.
- **Example.** `examples/ch11_security/oauth2-server-validate-ldap.cls`

### 11.6 OAuth 2.0 + PKCE for mobile clients

See §4.2.

### 11.7 SSL/TLS server certificate validation in IRIS — build the trusted CA chain

To enforce strict server-cert validation in an IRIS client SSL configuration:

1. Set `Server Certificate Validation = Require` on the SSL config.
2. Build the chain `.PEM` using IRIS-bundled OpenSSL:

   ```bash
   $IRIS_HOME/bin/openssl s_client -servername <hostname> -connect <hostname>:443 -prexit -showcerts
   ```

   **Critical:** the `-servername` parameter is REQUIRED for TLS Server Name Indication. Without it, `s_client` returns a default Kubernetes/wildcard cert and validation will fail mysteriously.

3. The output contains 2 certs (server + immediate CA). Append the ROOT CA fetched from the public source (e.g., USERTrust RSA Certification Authority) to complete the chain.
4. Order in the file: server cert → intermediate CA → root CA.

**Optimisation.** Once the chain works, REMOVE the server's own cert from the `.PEM` file — keep only the intermediate CA + root CA. The chain still validates because the server's own cert is sent in the TLS handshake. This decouples the IRIS client config from the server's annual cert renewal cycle.

- **Severity.** High.
- **Example.** `examples/ch11_security/ssl-trusted-ca-chain.sh`

### 11.8 ZAUTHENTICATE for external LDAP with password expiry

When migrating an application that authenticated against external LDAP with password-expiry-driven password change, implement via Caché/IRIS `ZAUTHENTICATE` mechanism (a customisable `%SYS` routine; implement to call `%SYS.LDAP`, force password change on expiry response).

- **Severity.** Medium.

### 11.9 `CSPSystem` is an internal user — give it its own strong password

`CSPSystem` is an internal account used by the Web Gateway. Give it its own strong, unique password — distinct from `_SYSTEM`, `Admin`, `SuperUser`. It is NOT a regular interactive user.

- **Severity.** Medium.

### 11.10 Initial Security Settings: prefer `Locked Down` on production interop hosts

Several legacy installs (2015, 2020) used `Normal` Initial Security. **In current IRIS the recommendation has shifted** — for production interop hosts use `Locked Down` when feasible (or `Normal` only if the network is fully trusted).

- **Validity.** Updated since 2015 — prefer Locked Down where operationally feasible.
- **Severity.** Medium.

### 11.11 SAML 2.0 attribute reference (regional health-record exchange)

When generating a SAML 2.0 assertion for a regional health-record exchange, the assertion's `<saml:AttributeStatement>` may be required to include attribute names such as (case-sensitive):

- `ResponsibleUser`, `Profile`, `ProviderOrganization`, `Entity`, `GivenName`, `FirstFamilyName`, `SecondFamilyName`, `DocumentType`, `documentNumber`, `code`, plus one or more region-specific identifier attributes (typically a regional patient identifier and an issuing-organisation code)

The list is **illustrative**. Attribute names, casing and the region-specific identifiers are defined by the exchange's own integration specification — take them from that spec, never from here.

- **Severity.** Low (reference data).

### 11.14 PKCE: IRIS gives you one private method, and the half that protects you is the server's

`skills/security` said "Authorization Code + PKCE — never `client_credentials` or implicit" and stopped.
Everything below is what that leaves the reader to discover.

**IRIS's only PKCE method is Private.** `%SYS.OAuth2.Authorization` carries 16 methods. Exactly one is
named for PKCE — `MakeCodeVerifier()` — and it is declared `Private`: calling it raises
`<PRIVATE METHOD>`. Measured, no **public** method on that class mentions a challenge or a verifier in its
name or its formal spec. So both halves of the client computation are yours to write.

**The challenge is base64url without padding, and plain Base64 is wrong three ways at once:**

| form | value | why it fails |
|---|---|---|
| `Base64Encode(sha, 1)` | `yXDQdtg4ee/M85tLOnFTjlJIFGMNoljyjRqcnoRUBc0=` | 44 chars; contains `/` and `=` |
| after `+/`→`-_`, `=` stripped | `yXDQdtg4ee_M85tLOnFTjlJIFGMNoljyjRqcnoRUBc0` | 43 chars, unreserved only |

`+`, `/` and `=` are all illegal in a `code_challenge`. A client sending the padded form is rejected — or,
against a lenient server, produces a mismatch that shows up intermittently.

**The hash argument order is load-bearing.** `$System.Encryption.SHAHash(256, pText)` is correct;
`SHAHash(pText, 256)` raises `<ILLEGAL VALUE>`.

**Where the parameters go.** There is no PKCE argument, but there is a channel — the `&properties` array:

```
GetAuthorizationCodeEndpoint(applicationName, scope, redirectURL, &properties,
                            *isAuthorized, *sc, responseMode, sessionId)
MakeAuthorizationCodeURL(client, token, redirect, &properties, *sc)
```

`code_challenge` and `code_challenge_method` go on the **authorization** request; `code_verifier` goes on
the **token** request. Sending the verifier on the first one discloses the secret and is the natural
mix-up, so keep the two steps in separate methods.

**And the half you cannot write.** *A server that never verifies the challenge still issues a token.* Every
line of a correct client implementation runs, the flow completes, a token comes back — and the protection
is entirely absent, because PKCE is a proof the **server** checks. Confirm on your authorization server
that the challenge is required and verified. A client-side PKCE implementation alone buys nothing.

**A verifier check needs an explicit flag, not the loop counter.** The first draft of the example ended its
character loop with `Quit i = tLen`, which is true both when the loop completed and when it broke on the
**last** character — so a verifier whose only illegal character was the final one was accepted. The test
caught it; the mutation set now reinstates that line so it cannot come back.

- **Not measured, and stated as such.** Server-side enforcement was not exercised: there is no OAuth2
  server here. `OAuth2.Server.Configuration` has **zero rows**, and the configuration classes
  (`OAuth2.Client`, `OAuth2.Server.Configuration`, `OAuth2.AccessToken`) exist **only in %SYS** — all three
  absent from the interop namespace, while `%SYS.OAuth2.Authorization` is present in both. So
  `MakeAuthorizationCodeURL`'s `client As OAuth2.Client` parameter names a class the interop namespace
  cannot see, and that dangling reference compiles anyway (§6.20).
- **On the test vector.** The challenge above was **measured, not quoted.** A recalled "RFC 7636
  Appendix B" pair was tried first and did not reproduce; what settled it was checking the primitive
  against a known digest — `Base64Encode(SHAHash(256,"abc"), 1)` is
  `ungWv48Bz+pBQUDeXa4iI7ADYaOWF3qctBD/YfIAFa0=` here and byte-identical from an independent SHA-256. Two
  agreeing implementations against one recalled constant means the constant was wrong.
- **Source.** Verified against IRIS for Health Community 2026.1, 2026-09-19.
- **Validity.** Still valid.
- **Severity.** CRITICAL — a malformed challenge and an unverifying server both leave a flow that completes.
- **Example.** `examples/ch11_security/oauth2-client-pkce.cls`,
  `examples/ch11_security/tdd-oauth2-client-pkce.cls`

### 11.13 Asserting Server Certificate Validation — `VerifyPeer`, and the config that looks configured

§11.7 step 1 is "Set `Server Certificate Validation = Require` on the SSL config". It is the point of
that section, and the only step whose omission leaves nothing to see: with validation off the
handshake **succeeds**, the connection works, every test passes, and the peer is unauthenticated for
ever. This section is the executable check.

**It lives in `%SYS`, and an application namespace can still reach it.** `Security.SSLConfigs` is not
in an application namespace's dictionary — `SELECT … FROM Security.SSLConfigs` gives `SQLCODE -30`,
and a late-bound `$classmethod("Security.SSLConfigs", …)` raises `<CLASS DOES NOT EXIST>`. The hop is
two lines, and the first one is the important one:

```objectscript
 New $Namespace                    // <- restores the caller's namespace on ANY exit, error included
 Set $Namespace = "%SYS"
```

Measured both ways: **with** `New $Namespace`, `before=[FHIRTEST] after=[FHIRTEST]`; **without** it the
namespace leaks — `after=[%SYS]` — and every later line in that job reads and writes the wrong
namespace's globals. In the example's own test suite, removing it reduced a five-method run to one
recorded method: the leak follows the runner out of the first test and derails the rest.

**What the platform already enforces, so you need not check it.** Measured:

| attempt | result |
|---|---|
| `Create` with `VerifyPeer=1`, no `CAFile` | `#986 CA File is required when Peer Verification or CRL File is specified` |
| `Create` with `VerifyPeer=1`, `CAFile` naming a file that does not exist | `#5012 File '…' does not exist` |
| `Create` with `VerifyPeer=1`, `CAFile` containing junk | `#743 CA certificate file … is not valid` |

You cannot turn validation on without a real, parseable CA chain on disk. That is good — and it is
also why the failure mode is what it is: **`VerifyPeer=0` is the path of least resistance.** The config
gets created with 0 because that is the only way to create it before the chain exists, and nobody comes
back. Measured on a clean IRIS for Health Community 2026.1, **both** shipped configurations —
`BFC_SSL` and `ISC.FeatureTracker.SSL.Config` — are `Enabled=1` with `VerifyPeer=0` and no CA file.

**And the state worth auditing for: `CAFile` set, `VerifyPeer` 0.** Nothing stops a working config
being switched back to no validation; the chain stays on disk, the config page still shows a CA file,
and validation is off. An audit that asks "is a CA file configured?" passes it. Call that one out
separately — it is the one a reviewer waves through.

**Nothing in the class says what the numbers mean.** `VerifyPeer` is a plain `%Library.Integer` with
`MINVAL 0`, `MAXVAL 3` and an **empty `VALUELIST`**; `Security.Datatype.SSLType` and
`Security.Datatype.BooleanYN` have empty `VALUELIST`s too. Every one of these settings reads back as a
bare number, and the meaning lives only in the Portal's labels — so write the threshold down once, in
a named constant, instead of scattering `= 0` comparisons.

**Reading the table is privileged**: `Security.SSLConfigs` declares
`RESOURCEREQUIRED = %Admin_Secure`. An audit must return the error rather than an empty report —
"no findings" and "not allowed to look" must never render the same way.

- **Source.** Verified against IRIS for Health Community 2026.1, 2026-09-18: every value by probe,
  the audit run against the live `%SYS` table from an application namespace.
- **Validity.** Still valid.
- **Severity.** High — the failure is a successful handshake with an unauthenticated peer.
- **Example.** `examples/ch11_security/ssl-config-verifypeer-assert.cls`,
  `examples/ch11_security/tdd-ssl-verifypeer.cls`

### 11.12 XAdES EPES signature policy (Spanish e-invoicing TicketBAI / facturae)

When integrating with Spanish public-sector e-invoicing (TicketBAI, facturae), the signature must include a `<xades:SignaturePolicyIdentifier>` block with the SHA-1 base64 digest of the policy PDF or URL. Reference: `https://www.facturae.gob.es/formato/Paginas/politicas-firma-electronica.aspx`.

- **Severity.** Low (reference).

---

## 12. Monitoring & operations

### 12.1 InterSystems API Manager (IAM) operational rules

#### 12.1.1 IAM upgrade RBAC orphan cleanup

During an IAM major-version upgrade (e.g. 0.34 → 2.x), corrupt rows in the embedded PostgreSQL `public.rbac_user_roles` table can block migration. Fix: shell into the IAM PostgreSQL container, connect via psql, and `DELETE FROM public.rbac_user_roles WHERE user_id='<id>';` for the offending rows before re-running the migration container.

```bash
docker exec -it <iam-db-container> /bin/bash
psql -U iam -h localhost
\dt
DELETE FROM public.rbac_user_roles WHERE user_id='<id>';
```

- **Severity.** Medium.

#### 12.1.2 IAM admin GUI cookie config must match Developer Portal cookie config

The cookie configuration in `KONG_ADMIN_GUI_SESSION_CONF` (docker-compose env var) must use the same `cookie_name`, `secret`, `cookie_samesite`, and `cookie_secure` settings as the Developer Portal's session config. Mismatch produces "login succeeds, then immediately logs out".

- **Severity.** Medium.

#### 12.1.3 Use `decK` for IAM declarative config sync

```bash
docker pull kong/deck
docker run -v /local/path:/tmp kong/deck:latest dump --kong-addr <url> -w <workspace> --with-id -o /tmp/content.yml
docker run -v /local/path:/tmp kong/deck:latest sync --kong-addr <url> -s /tmp/content.yml
```

- **Severity.** Low.

#### 12.1.4 Kong cross-version schema breaks: `run_on` field removed

When restoring Kong/IAM configuration from an older version into a newer one, plugin definitions that used `run_on` (a now-removed field) fail with HTTP 400 "schema violation (run_on: unknown field)". Clean the input YAML by stripping `run_on:` lines before sync.

**General rule:** when upgrading any declarative-config tool, expect schema-field deprecations to fail silently in the source YAML; pre-process before sync.

- **Severity.** Medium.

### 12.2 Operational requirements baked into a public FHIR Façade

See §4.7.

### 12.3 SAM (System Alerting and Monitoring)

A 2021 consulting agenda named SAM (Prometheus + Grafana + custom metrics) as a primary monitoring topic for IRIS for Health. Verify deployment recommendations against current InterSystems Capacity Planning Series.

- **Severity.** Medium.

### 12.4 Per-BO `Alt.SOAP.WebClient` for SOAP-trace files

See §6.2.

### 12.5 Alert-circuit dedup FunctionSet

See §7.2.

### 12.6 Resend and edit-and-resend: two APIs, and the shared body row that rewrites history

**The two calls do different things, and their names do not say so.** Measured on IRIS for Health
Community 2026.1 against a live production:

| call | what it does |
|---|---|
| `Ens.MessageHeader::ResendMessage(pHeaderId)` | **re-queues the original header.** No new header row. Measured: header 125 resent, the sink received its payload a second time, and the newest header id was still 125. One header, delivered twice — there is no second row in the Message Viewer to compare against. |
| `Ens.MessageHeader::ResendDuplicatedMessage(pOriginalHeaderId, *pNewHeaderId, pNewTarget, pNewBody, pNewSource, pHeadOfQueue)` | **creates a new header**, by default over the **same body row**. Measured: original header 123 / body 18 → new header 124 / body **18**. |
| `Ens.MessageHeader::NewDuplicatedMessage(*pNewHeader, pOriginalHeaderId, pNewTarget, pNewBody, pNewSource)` | the same duplication without queueing it — use when the header needs adjusting before it goes. |

`EnsPortal.MessageResendEdit::PerformResend(pHeader, pNewBody, *pNewHeaderId, *pText)` is what the
Management Portal's edit-and-resend page calls. It is an **instance method on a Zen page**, not an API:
read it to see the order of operations, and call `ResendDuplicatedMessage` from code.

**Both refuse to work without a running production**, and loudly:
`<Ens>ErrProductionNotRunning: No production is running` from `ResendDuplicatedMessage`, and
`<Ens>ErrGeneral: ProductionNotRunning; not resubmitting message '<id>'` from `ResendMessage`. Worth
knowing so this loud failure is not mistaken for the quiet one below.

**The quiet one.** `Ens.MessageHeader` references its body by `MessageBodyId` +
`MessageBodyClassName` — an id, not an object. So after a plain resend two headers point at one row,
and "fixing" that row rewrites what the **original** message says:

```
resend header 123  ->  new header 124, both on body 18
open body 18, set StringValue = "EDITED AFTER A PLAIN RESEND", %Save()
header 123 (the original) now reads   EDITED AFTER A PLAIN RESEND
header 124 (the resend)   now reads   EDITED AFTER A PLAIN RESEND
```

Nothing is corrupt and nothing errors. The Visual Trace stays perfectly coherent — it faithfully
renders the body each header points at, and they point at the same one. The audit trail now records
that the original message contained something it never contained, and there is no way to tell from
inside IRIS that it ever said anything else. This is the same shape as the FHIR QuickStream in §4.11:
a message that carries a reference, copied by a call that looks like it copies a payload.

**So: clone before editing.** And the order that matters is clone-then-edit, not save-then-resend —
`pNewBody` does **not** have to be saved first. Measured: an unsaved `%ConstructClone()` produced body
id 12 and the sink received its edited text, so `ResendDuplicatedMessage` persists it for you.

```objectscript
 Set tHeader = ##class(Ens.MessageHeader).%OpenId(pHeaderId)
 Set tBody   = $classmethod(tHeader.MessageBodyClassName, "%OpenId", tHeader.MessageBodyId)
 Set tClone  = tBody.%ConstructClone()          // no id yet, so an edit cannot reach the original
 Set tClone.StringValue = <the correction>      // edit the CLONE
 Set tSC = ##class(Ens.MessageHeader).ResendDuplicatedMessage(pHeaderId, .tNewId, pNewTarget, tClone)
```

**What links the pair is a string, and it is only on the new header.** Measured on headers 123/124:
the new header's `Description` is `"Resent 123"`; `SessionId` is the same on both (123);
`CorrespondingMessageId` is **empty** on both. And `Ens.MessageHeader.Resent` stayed **empty on both
headers after either API** — so despite the name, it is not what records a resend on these two paths,
and nothing at all marks the original as having been resent. A report that finds resends by filtering
on `Resent` returns nothing, and returning nothing looks exactly like "no resends happened".

- **Source.** Verified against IRIS for Health Community 2026.1, 2026-09-18: signatures from
  `%Dictionary.CompiledMethod`, behaviour by probe against a started production.
- **Validity.** Still valid.
- **Severity.** High — the failure mode is a rewritten audit trail with no error and a coherent trace.
- **Example.** `examples/ch12_monitoring/resend-edit-and-resend.cls`,
  `examples/ch12_monitoring/tdd-resend-edit-and-resend.cls`,
  `examples/ch12_monitoring/production-resend-fixture.cls`,
  `examples/ch12_monitoring/bo-message-sink.cls`

---

## 13. Migration of Interop productions

> Pure-platform migration topics (IP-swap upgrades, legacy `.cbk` restores, OpenVMS, Universe Multivalue, journal restore via `JRNRESTD`, mass-recompile baselines, generic OS install order) were trimmed out of this document — they are not interop-specific. What remains here is the interop-touching subset: credentials, auto-start, package shadowing, Windows service account for File adapters, startup protocols, and Mirth/Rhapsody migration paths.

### 13.7 Credentials migration: walk `Ens.Config.Credentials`, export, re-import

Ensemble credentials store passwords in a separate "Secondary" database encrypted with the instance key. Standard backup-restore preserves the credential RECORDS but the passwords are unreadable in the new instance. Recovery: write a small ObjectScript utility that walks all `Ens.Config.Credentials` instances in the source namespace, exports the credential pairs (name, username, password) to a file, then re-imports them on the target IRIS.

- **Severity.** High.
- **Example.** `examples/ch13_migration/credentials-export-reimport.cls`

### 13.8 NEVER auto-start migrated productions

Set `EnsembleAutoStart = 0` (or its IRIS equivalent) on the freshly installed/migrated IRIS. The restored productions point at REAL endpoints; auto-starting them will inject test traffic into production systems. Manually validate each component's settings before enabling.

- **Severity.** High.

### 13.9 `Ens.<X>` package shadowing fix

If a customer-written ObjectScript class is in package `Ens.<something>`, the ENSLIB-→-namespace mapping returns the system version (or none), shadowing the customer class and causing `<PROTECT>` runtime errors. Fix: export the affected classes, rename the package (prefix with a customer-owned namespace, e.g. `COD.<...>`), then re-import. **Side effect:** the storage definition changes; old persistent messages of the renamed class become unreadable.

- **Severity.** High.

### 13.11 IRIS service account on Windows: NOT LocalSystem when File adapters use UNC paths

Default Windows installs of IRIS run the service as `LocalSystem`, which has no rights to UNC paths. Any FileService / FileOperation / FTP-mount adapter that points at `\\server\share\...` will fail silently after migration. Fix: change the IRIS Windows service to run as a domain user with read/write to the UNC paths.

- **Severity.** High.

### 13.12 Production startup protocol — operational checklist template

A 30-step migration cannot be done from memory; one missed step ships a non-functional production. Build a documented, line-by-line startup protocol covering: disable user logins, wait for old-system backups, restore each `.bck` to its target directory, restore the CPF, reconfigure environment globals, modify routines for new file paths, register license / credentials, configure ODBC for new DSN, configure Reflection terminal connections.

- **Severity.** High (process).

### 13.14 Mirth → Ensemble migration

See §2.7.

### 13.15 Rhapsody → Ensemble migration

See §2.8.

---

## 14. Version-specific notes (interop-relevant)

> Pure-platform version notes (Cached Queries DB move in Caché 2017.2, generic SQL changes, `EnableLongStrings`, `SQL AnsiPrecedence` / `SQL AutoParallel`, `ccontrol`→`iris` command map, 2019 Mirror & Journal alert, IRIS 2025.1.2 ODBC issue) were trimmed out — they are not interop-specific. What remains is the small set of interop-relevant version notes.

### IRIS — BPL editor regression: `Missing BPL Data`

A class that compiles fine in Caché 2012 may report `Missing BPL Data` (i.e. `<XDATA BPL>` missing) on IRIS. The BPL editor in some IRIS versions silently strips the XDATA on first open. Fix: paste the original BPL XML back into the XDATA section and recompile.

- **Severity.** Medium.

### Ensemble vs IRIS default ports

| Default | Ensemble (≤2017) | IRIS (2018+) |
|---|---|---|
| SuperServer | 1972 | 1972 |
| Web (Apache) | 57772 | 52773 |

The SuperServer default is unchanged at 1972; only the web port moved. Never assume it — read the instance's own `iris.cpf` `[Startup] DefaultPort` (or `##class(Config.Startup).Get()`), which is authoritative, and remember that a container may publish it on a different host port.

Watch for hardcoded port references in client code and firewall rules during migration.

---

## 15. DICOM

DICOM on IRIS for Health is wiring and configuration, not parsing: `EnsLib.DICOM.*` handles the
protocol. The complete worked production is the vendored MIT snapshot under
`examples/external/workshop-iris-dicom-interop/` — 19 classes, compiled by the gate's tier 2b — and
this chapter is deliberately **not** a duplicate of it. It records the things that cost the most
attempts, each measured on IRIS for Health 2026.1 in an Interoperability-enabled application
namespace (45 `EnsLib.DICOM.*` classes are visible there, so none of this needs `%SYS`).

### 15.1 Three different methods are called `CreateAssociation`

This is the first thing to get straight, because the three have different arities and different
meanings, and an example copied from the wrong one fails in a way that names neither:

| call | arity | what it is |
|---|---|---|
| `EnsLib.DICOM.Util.AssociationContext.CreateAssociation(pCallingAET, pCalledAET, pTransferSyntaxes)` | 3 | the platform API: registers an AE pair with its presentation contexts |
| `EnsLib.DICOM.Adapter.TCP.CreateAssociation(&pREQUEST, &pACCEPT)` | 2, by reference | unrelated — the adapter negotiating a live association |
| `DICOM.Util.CreateAssociation(pCallingAET, pCalledAET, pTransferSyntaxes, pTypeList)` | 4 | the **vendored sample's own wrapper**, which adds `pTypeList` so a simulator is not offered every SOP class in the dictionary |

The `dicom` skill's `OnStart` example calls the **wrapper**, so its four arguments are right there and
wrong against the platform method. Check which one you are looking at before copying.

**Argument order is `(Calling, Called)`** on both of the AET-taking forms — the **initiator** first,
the **responder** second. Wire direction, not alphabetical and not IRIS-first: for an inbound C-STORE
where IRIS is the SCP, the remote modality is the *calling* AE and IRIS is the *called* one. AE-title
mismatch is the standard first-day failure, and it presents as an association that is refused with no
indication which side's title is wrong.

### 15.2 `AETExists` takes two arguments, and the class dictionary will tell you it takes none

`EnsLib.DICOM.Util.AssociationContext` carries an index named `AET`. That index generates eight
methods — `AETExists`, `AETDelete`, `AETOpen`, `AETCheck`, `AETSQLExists`, and three more — and
**every one of them reports `FormalSpec = ''` and `ClassMethod = False`** in
`%Dictionary.CompiledMethod`. Both are wrong. Measured:

```
##class(EnsLib.DICOM.Util.AssociationContext).AETExists("a","b")  ->  0     (two args accepted)
##class(EnsLib.DICOM.Util.AssociationContext).AETExists()         ->  <UNDEFINED>
```

So the usual "check it against the class dictionary rather than memory" rule has a blind spot, and
this is it: for an index-generated method the dictionary **understates** both arity and callability.
When a name looks like `<IndexName><Verb>`, look for that index in `%Dictionary.CompiledIndex` and
call the method instead of trusting its signature.

The `OnStart` guard that matters is therefore:

```objectscript
If '##class(EnsLib.DICOM.Util.AssociationContext).AETExists(tCalling, tCalled) {
    Set tSC = ##class(EnsLib.DICOM.Util.AssociationContext).CreateAssociation(tCalling, tCalled)
    If $$$ISERR(tSC) Quit tSC
}
```

### 15.3 An association context with zero presentation contexts saves clean

**Corrected 2026-09-18, and the correction is the useful part.** An earlier revision of this section
blamed a friendly name or transfer syntax "matching nothing". Measured, that path is **loud**:

```
CreateAssociation("A", "B", $ListBuild("1.2.3.4.not.a.syntax"))
  ->  <EnsDICOM>TransferSyntaxNotSupported: Transport Syntax '1.2.3.4.not.a.syntax' is NOT supported
      AETExists = 0, nothing saved
```

So is a blank AE title — `<EnsDICOM>BadCallingAET` / `BadCalledAET`, each naming *which* side is
wrong. The platform validates the values it is handed.

What it does not validate is the **content** of what it saved. An `AssociationContext` with an empty
`PresentationContexts` list passes `%ValidateObject()`, passes `%Save()`, and makes `AETExists`
return 1 — measured: `newContexts=0 validate=OK save=OK AETExists=1`. So the `OnStart` guard in §15.2
is satisfied for ever by a context that offers the remote AE nothing, every association is refused at
negotiation, and there is no error at configuration time and nothing in the Event Log.

Two routes produce one, and neither involves a bad UID:

1. **A type list that matches nothing.** The platform's `CreateAssociation` has **no** type-list
   argument — the vendored sample's four-argument wrapper does (§15.1), and it substring-matches
   `pTypeList` entries against the dictionary's *descriptions*. Measured on 289 abstract syntaxes:

   | call | presentation contexts |
   |---|---|
   | platform `CreateAssociation(calling, called)` | **237** |
   | wrapper, `pTypeList` = `("Storage","FIND")` | 209 |
   | wrapper, `pTypeList` = `("Storage")` | 197 |
   | wrapper, `pTypeList` = `("Storge")` — one typo | **0**, and it returns `$$$OK` |

   Worse than silent: the wrapper **deletes the pre-existing context first**. Measured — register
   `("Storage")` for a pair (197 contexts), then re-run the same pair with `("Storge")`, and the
   result is 0 contexts and `$$$OK`. A typo on a redeploy destroys a working configuration.
2. **A hand-built or imported context** — `%New(calling, called)` then `%Save()` with nothing
   inserted, or an `ImportXML`/`ImportAssociation` of a file that carries none.

The check is therefore not "did `CreateAssociation` succeed" but "does the saved context have
presentation contexts": `EnsLib.DICOM.Util.AssociationContext.PresentationContexts` is a
`list Of EnsLib.DICOM.Util.PresentationContext`, and a count of zero is the finding. Narrowing the
list deliberately is legitimate and is why the wrapper exists — some simulators and older SCPs refuse
a request carrying 237 presentation contexts. Narrowing it to nothing is the defect, and by its
return value the two are identical.

- **Example.** `examples/ch15_dicom/utl-dicom-association-registrar.cls`,
  `examples/ch15_dicom/tdd-dicom-onstart-associations.cls`

### 15.4 Modality Worklist date parsing — `$ZDATEH(value, 5)` and the error trap

A C-FIND for a worklist arrives with `DataSet.StudyDate` in DICOM's `YYYYMMDD`, which is `$ZDATEH`
**format 5**. Measured:

| input | `$ZDATEH(v, 5)` | with the error-trap argument |
|---|---|---|
| `20260918` | `67831` | `67831` |
| `2026-09-18` | `67831` | `67831` |
| `notadate` | **`<ILLEGAL VALUE>`** | `-1` |
| `20261332` | **`<ILLEGAL VALUE>`** | `-1` |

The trap is the **ninth** positional argument: `$ZDATEH(v, 5, , , , , , , -1)`. Without it, a malformed
or absent date throws inside the worklist process — and the failure mode that matters is not the
throw. It is that a modality asking for a worklist gets **no C-FIND response at all**, or an empty
one, while IRIS shows a green production with the query sitting in the trace. Nothing looks wrong
from the IRIS side; the modality's screen is simply blank.

Format 5 also accepts the dashed form, which is worth knowing because it means a `2026-09-18` slipping
in from a non-DICOM source parses rather than failing loudly.

- **Validity.** Verified against IRIS for Health 2026.1 — compiled and executed.
- **Severity.** High (every failure mode here is a green production and a blank modality).
- **Example.** `examples/ch15_dicom/dicom-mwl-date-functionset.cls`, and the complete production under
  `examples/external/workshop-iris-dicom-interop/`.

### 15.7 A C-FIND reply is N Pending then exactly one terminal status — including when there are zero rows

A C-FIND response is a **sequence**, not a message:

| reply | `CommandSet.Status` | meaning |
|---|---|---|
| match 1 … N | `65281` | Pending: Optional Keys Supported (`0xFF01`) |
| terminal | `0` | Success — the query is complete |

**The terminal message is sent whether or not there were any matches.** Zero rows is a complete, successful
query, reported as one terminal Success with no Pending before it. A responder that returns early on an
empty result set sends nothing at all, and the modality waits.

**What going wrong looks like, and why it is expensive.** Omit the terminal message and every Pending was
delivered successfully: the Event Log shows N successful sends, the production is green, the trace is full
of completed sends. The modality is simply still waiting. **There is no error anywhere to find — the defect
is an absence.**

**The platform does not name these numbers.** Measured against `EnsDICOM.inc`:

| macro | result |
|---|---|
| `$$$MsgTyp2Str` | **compiles clean** — the include *does* name command fields |
| `$$$Pending` | `MPP5610 Referenced macro not defined` |
| `$$$Success` | `MPP5610` |
| `$$$PendingKeys` | `MPP5610` |
| `$$$DICOMStatusPending` | `MPP5610` |

So the include translates the *command field* and says nothing about the *status*. The vendored workshop
process writes the literal with a comment beside it —
`Set tSC=pDocOut.SetValueAt(65281,"CommandSet.Status")` — and that is the best available. Put the two
numbers in named parameters so they are written once; that is the most a project can do when the platform
offers no macro.

**65281 is `0xFF01`.** DICOM has two Pending statuses: `0xFF00` (matches continuing) and `0xFF01` (matches
continuing, some optional keys unsupported). The workshop uses `0xFF01`, which is the honest choice when the
query did not honour every requested key.

**Test "not Pending", not "equals Success".** A refusal (`0xA700`) or a failure (`0xC000`) also ends the
query. A responder that only ever *sends* `0xFF01` can treat everything else as terminal, but one that
*receives* replies must accept **both** `0xFF00` and `0xFF01` as Pending — the oracle records that
asymmetry rather than leaving it implied.

- **The zero-row case is the only one that catches the real defect.** Measured by mutation: guarding the
  terminal reply on `pRowCount > 0` is caught by the zero-row test and by nothing else, because 1 row and N
  rows both still look correct.
- **Two compile traps met writing this.** `Include EnsDICOM` must precede the `Class` statement — inside the
  class body it is `#5559`. And a `/* … */` inside a `///` header line is also `#5559`: the class parser
  counts those blocks even in documentation comments.
- **Source.** Verified against IRIS for Health Community 2026.1, 2026-09-19: five macro-compile probes, the
  sequence run for 0, 1 and 5 rows, and the vendored `WorkListProcess` dispatch loop read.
- **Validity.** Still valid.
- **Severity.** High — the failure produces no error, only a modality that never finishes.
- **Example.** `examples/ch15_dicom/bp-mwl-findresponse-sequence.cls`,
  `examples/ch15_dicom/tdd-mwl-findresponse-sequence.cls`

### 15.6 DICOM query/retrieve is a quartet, not a duplex pair — and the vendored snapshot's own reply leg dangles

§15.5 shows the duplex **pair**: one service, one operation, each naming the other. That is right for
store-and-forward and wrong for query/retrieve.

**Why it is not a pair.** C-FIND and C-MOVE are separate conversations, and the images a C-MOVE asks for
do not return on the C-MOVE association — the peer opens a **new** association and does C-STORE back to
you. Read from the vendored workshop production's 17 items, the legs are:

| leg | items | what it is |
|---|---|---|
| C-FIND | `QueryService` → `DICOM Query Process` | query in, matched, answered |
| C-MOVE | `MoveService` → `DICOM Move Process` | retrieve request in, accepted |
| C-STORE **in** | `DICOM Store In` → `DICOM Store Process` | the images **arriving** — a third leg |
| outbound | `DICOM TCP Out` (duplex: `DICOM Query Process`) | the association IRIS opens |

Wire "query/retrieve" as one service/operation pair and C-FIND works while the C-MOVE's instances have no
inbound item to land on. The peer's C-STORE association is refused and the only symptom is that nothing
arrives.

**There are two item-reference settings here, not one.** `DuplexTargetConfigName` is the platform's
service/operation-to-process partner. `OperationDuplexName` is the workshop's **own** convention for the
process-to-operation direction — measured, **zero** classes on the instance declare such a property; its
BPs carry `Parameter SETTINGS = "OperationDuplexName"` plus a matching `Property`. A project-defined
setting still names an item, so a dangling value breaks the same way.

**And the vendored snapshot has a broken round trip.** Its five `DuplexTargetConfigName` values: four
resolve, and

```
item `DICOM Store DCM TCP Out`   DuplexTargetConfigName="DICOM STOWRS Process"   NO SUCH ITEM
```

The item that exists is **`DICOM StowRs Handler`** — a rename near-miss in both the casing *and* the final
word, so even a case-insensitive check would not match. Combined with
`DICOM StowRs Handler`'s own `OperationDuplexName="DICOM Store DCM TCP Out"` (which does resolve), the
STOW-RS leg can **send and never receive**: the handler reaches its operation, and the operation's return
path names nothing.

**A `<Setting>` value is a string, so nothing compiles wrong.** Tier 2b compiled that snapshot clean for as
long as it has been vendored. **Tier 2b now scans the vendored tree** for item references that name no item
and fails on any **new** one, with this defect recorded in `scripts/external_baseline.json` under
`known_dangling` — it is a read-only mirror, so it is recorded rather than edited. The check was
positive-controlled by injecting a second dangling value into the snapshot (restored, sha-verified): it
reported `NEW` and failed the tier. C8 and this scan now share one `ITEM_REF_SETTINGS` constant so the bank
and the mirror cannot drift apart.

**What C8 still cannot do, and the oracle covers.** C8 checks that a name resolves — one direction. A pair
where `BS.A` names `BP.B` while `BP.B`'s partner is something else satisfies C8 and still breaks. Note the
check is "every name **resolves**", not "every pair is symmetric": a process legitimately names no partner,
because it is reached *by* its partner.

- **A note on reading item settings.** `Ens_Config.Item` is a queryable table, but **`Ens.Config.Setting`
  has no SQL projection** — `SELECT … FROM Ens_Config.Setting` is `SQLCODE -30, Table 'ENS_CONFIG.SETTING'
  not found`. A join written that way returned `""` for every item and the suite reported *"four items
  carry a DuplexTargetConfigName, found 0"*, which reads as a wiring defect and was a missing table. Walk
  `##class(Ens.Config.Item).%OpenId(id).Settings` instead.
- **Not asserted from inside IRIS, deliberately.** The upstream defect is guarded on the host, because the
  gate container has no bind mount of the repo (`docker inspect` reports no mounts) — an IRIS-side test
  reading that file could only fail environmentally or be skipped.
- **Source.** Verified against IRIS for Health Community 2026.1, 2026-09-19.
- **Validity.** Still valid.
- **Severity.** High — wired as a pair, the retrieve leg silently has nowhere to land.
- **Example.** `examples/ch15_dicom/production-dicom-query-retrieve.cls`,
  `examples/ch15_dicom/bp-dicom-leg.cls`,
  `examples/ch15_dicom/tdd-dicom-query-retrieve.cls`

### 15.5 Registering DICOM associations from OnStart — and the verify step that makes it worth doing

An association context is **data in the namespace**, not part of the production definition. It is not
in source control, a deployment package does not carry it, and `%Installer` does not create it. A
production exported, imported and started in a fresh namespace therefore comes up with no association
contexts at all and refuses every association — green production, blank modality, empty Event Log.

Registering from `Ens.Production::OnStart(pTimeStarted As %String) As %Status` — a **ClassMethod**,
whose base implementation is empty — makes the configuration part of the deployable and idempotent.
Three things make the difference between an `OnStart` that helps and one that does not:

1. **Verify the count, not the status.** `$$$OK` from `CreateAssociation` and a true `AETExists` are
   both true of the empty context in §15.3. Read `PresentationContexts.Count()`.
2. **Repair rather than report.** If a context exists with zero presentation contexts, the
   `If 'AETExists(...)` guard will skip creation for ever and nothing else in the system will fix it.
   `AETDelete` then `CreateAssociation`, then re-count.
3. **Log the number.** A start line reading `DEMO_MODALITY->DEMO_IRIS=237 contexts` is auditable; one
   reading `associations OK` is the same sentence the broken case would print.

Returning an error from `OnStart` stops the production from starting, which is the right default here:
a misconfigured association is a reason not to come up, not something to learn from a modality's blank
screen three days later. A deployment that would rather start degraded should log the status and return
`$$$OK` — deliberately, and visibly.

**The AE titles are ADAPTER settings**, not host ones: `EnsLib.DICOM.Adapter.TCP`'s SETTINGS are
`LocalAET,RemoteAET,TraceVerbosity,ARTIM,TXTIM`, while the host (`EnsLib.DICOM.Service.TCP` /
`.Operation.TCP`, both `EnsLib.DICOM.Duplex.TCP`) contributes only `DuplexTargetConfigName`. Both host
classes declare `ADAPTER = EnsLib.DICOM.Adapter.TCP`. And both are **duplex** — one TCP association
carries request and response — which is why each names the other with `DuplexTargetConfigName` rather
than `TargetConfigNames`.

The titles therefore appear twice: in the production's adapter settings and in whatever `OnStart`
registers. That duplication is real and unavoidable; the example's test reads them back out of the
production definition rather than retyping them a third time.

- **Source.** Verified against IRIS for Health Community 2026.1, 2026-09-18: signatures from
  `%Dictionary.CompiledMethod`, counts and statuses by probe.
- **Validity.** Still valid.
- **Severity.** High — every failure mode in this section is a green production that negotiates nothing.
- **Example.** `examples/ch15_dicom/production-dicom-onstart-associations.cls`,
  `examples/ch15_dicom/utl-dicom-association-registrar.cls`,
  `examples/ch15_dicom/tdd-dicom-onstart-associations.cls`

## Appendix B — References

### Public InterSystems / community repos cited

- `https://github.com/intersystems-ib/SAML-COS` — SAML 2.0 ObjectScript implementation, addresses the charset bug (§11.1).
- `https://github.com/intersystems-ib/SAML11-COS` — SAML 1.1 ObjectScript implementation (§11.4).
- `https://github.com/intersystems-ib/Healthcare-HL7-XML` — HL7 v2 in XML form (§2.6).
- `https://github.com/intersystems-ib/workshop-iris-dicom-interop` — DICOM interop workshop (local snapshot at `BestPractices/external/workshop-iris-dicom-interop/`).
- `https://github.com/PYDuquesnoy/IRIS-Interop-Deployment` — open-source deploy tool (§9.1).

### InterSystems documentation

Cited for verification:

- ZAUTHENTICATE customisation in `%SYS`.
- HL7 community CDA stylesheet (post-April 2014 patched version) — `http://gforge.hl7.org/gf/project/strucdoc/frs/?action=index`.

### Third-party references (cited as context)

- A regional health-record exchange SAML security guide (partner-supplied integration documentation).
- Spanish XAdES EPES signature policy hashes — `https://www.facturae.gob.es/formato/Paginas/politicas-firma-electronica.aspx`.

### Validity-tag taxonomy

Restated from "How to read this document"; every rule and every example header uses one of these:

| Tag | Meaning |
|---|---|
| `Still valid` | Applies to current IRIS as written |
| `Resolved in IRIS X.Y` | The underlying defect or limitation was fixed in that release |
| `Superseded by ...` | A newer mechanism replaces the pattern described |
| `Historical` | Kept for context; do not apply to new work |
| `Verify against current docs` | Was true when recorded; re-check before relying on it |
