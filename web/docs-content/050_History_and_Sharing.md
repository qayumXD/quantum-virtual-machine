---
title: History and sharing
group: Use the Workbench
order: 40
summary: Where your past runs are kept, what the Est. QPU Equiv. counter means, and how to share circuits and docs pages.
---
# History and sharing

## Your run history

Open **Docs & History** and switch the sidebar to **History** to see the runs you started in this browser: when they ran, the engine, number of qubits and gates, shots, runtime and the estimated cloud price.

- History is stored **only in this browser** (local storage), up to the last 60 runs. Nothing is uploaded, and another browser or device will not see it.
- The automatic Bell-state run when the page opens is not recorded; only runs you start yourself are.
- **Clear Local Logs** deletes the list from this browser. It cannot be undone.

> [!NOTE]
> A self-hosted QVM server can be configured to also keep runs in a shared database. The public demo does not do this, and the History view says which mode is active.

## The Est. QPU Equiv. counter

The pill at the top right adds up what your runs in this tab would have cost on the cloud QPU selected in Studio's **Target Cloud QPU Vendor**. It is a way to see the value of testing locally, not a bill: QVM never charges you, and the figure resets when you close the tab.

## Sharing a circuit

- **Export** in Studio gives you the circuit as OpenQASM 2.0, a `cURL` command, or the JSON request, ready to copy.
- To share a circuit with someone using the Workbench, send them the OpenQASM text; they can paste it into the editor or save it as a `.qasm` file and use **Import**.

## Sharing a docs page

Every docs page has its own address. The address bar changes to something like `…#doc-040_PreFlight_Checks` when you open a page; send that link and it opens straight on the same page.
