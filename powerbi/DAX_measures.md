# Power BI - data model and DAX measures

Source: `output/powerbi_dataset.xlsx` (made by `python export_powerbi.py`).
Tables: Applications, Flags, Steps, Events, Reviews (after reviews exist), IntakeLog (after the watcher runs), Monitor.

## 1. Load and model

1. Power BI Desktop > Get data > Excel workbook > select all sheets > Transform data.
2. In Power Query, set types: `pipeline_ms`, `duration_ms`, `minutes`, `corrections` = Decimal/Whole number;
   `wrong_number_or_flag`, `missed_risk` = True/False; timestamps = Date/Time.
3. Add a key column to Applications, Flags and Steps (Add column > Custom column):
   `RunApp = [run_id] & "|" & [app_id]`
4. Relationships (Model view):
   - Applications[RunApp] 1 -> * Flags[RunApp]
   - Applications[RunApp] 1 -> * Steps[RunApp]
   - Reviews relate on app_id only, so filter the report to ONE run (slicer on Applications[run_id]).

## 2. Measures (create a table called `_Measures` to hold them)

```DAX
Applications = COUNTROWS ( Applications )

Ready for Review % =
DIVIDE (
    CALCULATE ( COUNTROWS ( Applications ), Applications[status] = "READY_FOR_HUMAN_REVIEW" ),
    [Applications] )

Returned to RM % =
DIVIDE ( CALCULATE ( COUNTROWS ( Applications ), Applications[status] = "RETURNED_TO_RM" ), [Applications] )

Manual Fallback % =
DIVIDE ( CALCULATE ( COUNTROWS ( Applications ), Applications[status] = "MANUAL_QUEUE" ), [Applications] )

Drafted = CALCULATE ( COUNTROWS ( Applications ), Applications[verifier_status] IN { "PASS", "FAIL" } )

Verifier First Pass % =
DIVIDE (
    CALCULATE ( COUNTROWS ( Applications ),
                Applications[verifier_status] = "PASS", Applications[verifier_attempts] = 1 ),
    [Drafted] )

Flags Raised = COUNTROWS ( Flags )
High Severity Flags = CALCULATE ( COUNTROWS ( Flags ), Flags[severity] = "HIGH" )
Flags per Drafted Memo = DIVIDE ( [Flags Raised], [Drafted] )

Permission Denials = CALCULATE ( COUNTROWS ( Events ), Events[event] = "permission_denied" )
Step Errors = CALCULATE ( COUNTROWS ( Events ), Events[event] = "step_error" )
Avg Pipeline ms = AVERAGE ( Applications[pipeline_ms] )
Avg Step ms = AVERAGE ( Steps[duration_ms] )

-- Time study (needs Reviews)
Assisted Reviews = CALCULATE ( COUNTROWS ( Reviews ), Reviews[mode] = "assisted" )
Avg Manual Minutes = CALCULATE ( AVERAGE ( Reviews[minutes] ), Reviews[mode] = "manual" )
Avg Assisted Minutes = CALCULATE ( AVERAGE ( Reviews[minutes] ), Reviews[mode] = "assisted" )
Time Reduction % = DIVIDE ( [Avg Manual Minutes] - [Avg Assisted Minutes], [Avg Manual Minutes] )

Draft Usable % =
DIVIDE (
    CALCULATE ( COUNTROWS ( Reviews ), Reviews[mode] = "assisted",
                Reviews[draft_quality] IN { "Usable as drafted", "Usable after edits" } ),
    [Assisted Reviews] )

Corrections per Memo =
DIVIDE ( CALCULATE ( SUM ( Reviews[corrections] ), Reviews[mode] = "assisted" ), [Assisted Reviews] )

Wrong Number Rate =
DIVIDE ( CALCULATE ( COUNTROWS ( Reviews ), Reviews[mode] = "assisted",
                     Reviews[wrong_number_or_flag] = TRUE () ), [Assisted Reviews] )

Missed Risk Rate =
DIVIDE ( CALCULATE ( COUNTROWS ( Reviews ), Reviews[missed_risk] = TRUE () ), COUNTROWS ( Reviews ) )
```

```DAX
-- Automation layer (needs IntakeLog)
Files Received = COUNTROWS ( IntakeLog )
Rejected at Intake % =
DIVIDE ( CALCULATE ( COUNTROWS ( IntakeLog ), IntakeLog[outcome] = "REJECTED_AT_INTAKE" ), [Files Received] )
Auto Ready % =
DIVIDE ( CALCULATE ( COUNTROWS ( IntakeLog ), IntakeLog[outcome] = "READY_FOR_HUMAN_REVIEW" ), [Files Received] )
Avg Minutes Received to Ready =
CALCULATE ( AVERAGE ( IntakeLog[minutes_received_to_ready] ),
            IntakeLog[outcome] = "READY_FOR_HUMAN_REVIEW" )
```

Note: IntakeLog has its own run_id per watcher scan. Do not filter it with the Applications run_id
slicer; give the automation visuals their own slicer on IntakeLog[received_at] (date).

Format: all `%` measures as Percentage, 1 decimal. Show "n/a" when blank:
card visual > Format > Callout value > Blank = "n/a".

## v3 additions (tables from the database)

`powerbi_dataset.xlsx` now also has **Decisions** (maker, checker, decision, analyst/officer minutes),
**LowConfidence** (figures below 90% confidence), **Alerts** (monitor agent) and **ApplicationsDB**.

```DAX
Reviews Done (web) = COUNTROWS ( Decisions )
Avg Analyst Minutes (web) = AVERAGE ( Decisions[analyst_minutes] )
Avg Officer Minutes (web) = AVERAGE ( Decisions[officer_minutes] )
Override Rate =
DIVIDE (
    CALCULATE ( COUNTROWS ( Decisions ),
        FILTER ( Decisions, Decisions[draft_quality] = "Not usable"
                 || Decisions[wrong_number_or_flag] = 1 || Decisions[missed_risk] = 1 ) ),
    [Reviews Done (web)] )
Low-Confidence Files = DISTINCTCOUNT ( LowConfidence[app_id] )
Open Alerts = COUNTROWS ( Alerts )
```
