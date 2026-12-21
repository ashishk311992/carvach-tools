# 0010. Contributor licence agreement with CLA Assistant

* Status: Accepted (Ashish delegated the decision, 2026-12-21)
* Date: 2026-12-21

## Context

The tools are Apache 2.0, and CarVach (a brand of Yaanpedia Technology Private Limited) plans paid workbench editions built on them. Outside contributions must be usable in those editions, and contributors' patents must not threaten users. The process should cost contributors one comment, and must not send contributor data to a new third-party service.

## Decision

* Use our own short CLA, `CLA.md` at the repository root, modelled on the Apache individual and corporate CLAs: the contributor keeps copyright and grants a broad copyright licence (including sublicensing under any terms) and a patent licence with a litigation termination clause. One document covers individuals and companies.
* Collect signatures with the CLA Assistant Lite GitHub Action (Apache-2.0, `.github/workflows/cla.yml`). Contributors sign by commenting on their first pull request. Signatures are stored as JSON in this repository on the `cla-signatures` branch.
* Maintainers employed by CarVach are covered by their employment terms; their accounts can be added to the action's allowlist.

## Consequences

* CarVach can ship contributions in commercial editions and relicense future versions. Released Apache 2.0 versions stay Apache 2.0.
* Some contributors avoid CLAs. That cost is accepted because the open-core plan depends on it.
* The CLA text has not been reviewed by a lawyer. Have it reviewed under Indian law before the first outside pull request is merged.

## Alternatives considered

* **Developer Certificate of Origin (DCO)**: lighter, but grants no rights beyond the Apache licence, so contributions could not be relicensed for paid editions.
* **Copyright assignment**: gives the most control but puts off many contributors and companies.
* **Hosted CLA Assistant (cla-assistant.io)**: stores signatures with a third party.
* **Unmodified Apache ICLA and CCLA**: written for the ASF and refer to it by name; ours keeps the same terms in a single shorter document.
