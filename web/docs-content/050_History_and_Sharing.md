---
title: History and sharing
group: Use the Workbench
order: 40
summary: Where your past runs are kept, what the Est. QPU Equiv. counter means, and how to share circuits, Pre-Flight reports and docs pages.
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

The quickest way is a link. In Studio, open **Export** and pick **Share link**, then **Copy to Clipboard**.

- The link holds the circuit and your Studio settings: device, engine, routing, shots, seed, noise, observable, mitigation, calibration age and any injected fault. Whoever opens it gets the same setup, and it runs straight away.
- Everything is packed into the part of the address after `#`, which browsers never send to a server. Nothing is stored anywhere, so the link keeps working as long as QVM does, and nobody can look it up.
- The circuit is compressed, so typical circuits make links of a few hundred characters. A circuit too long for a link (over 8,000 characters once packed) gets a **Download .qasm** button instead; send the file and the recipient uses **Import**.
- A link only opens the Workbench it was made in, with the recipient's own server. Settings a link cannot carry safely are left unchanged, and the Execution Console says how many.

**Export** also gives you the circuit as OpenQASM 2.0, a `cURL` command, or the JSON request.

## Sharing a Pre-Flight result

After a Pre-Flight check, **Export → Pre-Flight report** writes the result up as Markdown, ready to paste into an issue, a lab notebook or a chat:

- the verdict, with any **borderline** or **tie** notes, and the price of one run on your vendor;
- the inputs (shots, observable, calibration age, drift draws, any injected fault) and the circuit itself;
- the table of chips with their worst-case fidelity and its 95% range;
- the ZNE advice with the break-even shot count, and the cost of one run on every vendor, with the date the prices were checked;
- a short "how to read this" section, and a link that reopens the checked circuit in QVM.

**Download .md** saves the report; **Download .json** saves the full Pre-Flight response together with the request that produced it, for scripts or later comparison. The report describes the check as it was run, even if you have edited the circuit since.

## Sharing a docs page

Every docs page has its own address. The address bar changes to something like `…#doc-040_PreFlight_Checks` when you open a page; send that link and it opens straight on the same page.
