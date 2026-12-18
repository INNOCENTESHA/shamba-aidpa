# Shamba AI: AIDPA application notes and six-month pilot plan

*Draft to adapt for the AIDPA application. Replace the bracketed items with your
organisation's details.*

## Programme at a glance

| | |
|---|---|
| Programme | AI Diffusion Pathways for Agriculture (AIDPA) |
| Run by | AI Hub for Sustainable Development, co-led by Italy's Ministry of Enterprises and Made in Italy (MIMIT) and UNDP; G7-endorsed and aligned with the Italy–Africa Mattei Plan |
| Delivery and platform partner | DeepLeaf |
| Countries | Ghana, Italy, Kenya, Morocco, Rwanda, **Tanzania**, Tunisia; **one venture is selected per country** |
| Information session | **4 December 2026**, 10:30–11:30 CET (12:30–13:30 EAT) |
| Application deadline | **15 December 2026, 23:59 CET** (01:59 EAT on 16 December) |
| Programme | February – July 2027 |
| Demo Day | **3 August 2027** |
| Contact | aihubfordevelopment@undp.org |

**What selected ventures get:** (1) free access to the AI platform, SDKs and APIs until
31 July 2027; (2) cohort workshops; (3) venture-specific workshops; (4) technical assessments to
build, integrate and adapt the product; (5) progress check-ups; (6) pilot sites, real users and
customer introductions, supported by local partners.

**Expected by the end:** a product adapted to local needs and tested with real users, and the
capacity to keep developing it after the cohort.

## 1. Problem

Tanzania's agriculture faces growing climate stress: shifting masika and vuli rains, drought, and
pest outbreaks such as fall armyworm (viwavijeshi vamizi). The knowledge to respond exists in
TARI, Sokoine University of Agriculture, the Ministry of Agriculture and TPHPA. But it often fails
to reach smallholders when and where they need it. Extension officers (Maafisa Ugani) are spread
thin, so farmers decide with limited or delayed advice.

## 2. Solution

**Shamba AI** is an AI farm advisor. It answers in **Kiswahili or English**, reads **photos** of
crops, pests and animals, and fits its advice to the farmer's **region, crop and season**. It
supports Maafisa Ugani rather than replacing them: pesticide, veterinary and uncertain cases are
escalated to them.

**Status:** a working web prototype. It runs today on the Claude API and already includes:
- streamed bilingual chat, photo diagnosis and a farm profile;
- a **local knowledge base** with a draft → agronomist-validated workflow;
- **consent-based, anonymised pilot logging** (no names, phone numbers removed, photos not stored);
- **farmer ratings** (👍/👎) and an **agronomist review dashboard** that tracks the approval rate
  against the ≥ 90% target and exports CSV for impact reporting;
- **advisor tools** that check the TPHPA register, market prices and the TMA rain outlook from official data
  the team loads, and record urgent cases for the Afisa Ugani;
- **three back-office agents (Claude Managed Agents)**: a weekly pilot analyst (impact report), a knowledge
  curator (drafts entries from TARI / Ministry / SUA documents, with page references) and an answer-triage agent
  that puts risky answers at the top of the agronomists' review queue.

**Architecture for AIDPA:** the programme treats AI as shared infrastructure. Shamba AI would
therefore add **DeepLeaf's agriculture intelligence** (via its platform, SDKs and APIs) next to the
current language model:

- **DeepLeaf platform:** crop and disease intelligence and validated agricultural knowledge [confirm
  the platform's exact capabilities at the 4 December information session].
- **Language layer:** Kiswahili/English conversation, explanation, and adapting advice to the
  farmer's context.
- **Back-office agents:** the analyst, curator and triage agents keep the knowledge base, review queue and
  impact reporting up to date. Each run is capped in cost and has no internet access.
- **Local knowledge base:** TARI/MoA crop calendars, TPHPA-registered product lists, and regional
  rainfall patterns, curated with partner agronomists.

## 3. How we meet the selection criteria

| AIDPA criterion | Shamba AI evidence |
|---|---|
| Ability to carry out the plan | Working prototype already built; team: [names, roles, track record] |
| Relevance to local development priorities | Food security and climate resilience for smallholders; supports the extension system ([cite the relevant Agricultural Sector Development Programme (ASDP II) goals]) |
| Access to local agricultural knowledge | Partners: [agronomist / TARI centre / SUA contact]; TPHPA product register; [farmer groups / AMCOS] |
| Product readiness | Live prototype: bilingual chat, photo diagnosis, farm profile; streaming answers; safety rules for input advice |
| Responsible data use | No personal data stored in the prototype; pilot adds informed consent and data minimisation, in line with Tanzania's Personal Data Protection Act (2022) |
| Commercial sustainability | Paying channels: input dealers, cooperatives / AMCOS, NGOs and district councils (B2B2C); farmers use it free |
| Route to farmers | [Named farmer groups / AMCOS in pilot regions]; lead-farmer champions; WhatsApp and SMS for wider reach |

## 4. Six-month pilot plan (February – July 2027)

| Month | Milestone | Measure of success |
|---|---|---|
| **Feb 2027** | Onboard to the DeepLeaf platform; integrate its APIs; agronomist review of 200 test questions (maize, beans, rice, cashew, poultry) | Integration live; ≥ 90% of answers rated safe and correct |
| **Mar 2027** | Onboard [2] farmer groups in [Morogoro, Mbeya]; train lead farmers and Maafisa Ugani | 200 active farmers |
| **Apr 2027** | WhatsApp channel and Kiswahili voice notes | ≥ 40% of questions via WhatsApp |
| **May 2027** | SMS/USSD short-answer mode for feature phones | First 100 feature-phone users |
| **Jun 2027** | Outcome measurement: pest response time, input savings, satisfaction | Survey of ≥ 150 farmers |
| **Jul 2027** | Cost and impact report; sign a channel partner; prepare Demo Day | Cost per farmer per season; ≥ 1 signed partner |
| **3 Aug 2027** | **Demo Day** | Live demo with field results |

## 5. Safety and responsible AI

- Pesticide and drug advice is limited to TPHPA-registered products and always refers the farmer
  to the Afisa Ugani.
- The model is instructed not to invent prices, statistics or regulations, and to say when it is
  unsure.
- Agronomists review a weekly sample of answers, starting with those the triage agent marks high risk;
  their flags feed back into the prompts and the knowledge base.
- The advisor names a product, price or forecast only when its tools find it in data loaded from an
  official source (TPHPA register, price bulletins, TMA outlook).
- Farmers give informed consent; only the data needed is collected; photos are used only for
  diagnosis.

## 6. Team and ask

[Founders and roles; agronomy partner; tech lead; why you are the team to deliver this in Tanzania]

**Ask:** selection as Tanzania's AIDPA venture; DeepLeaf platform access; pilot sites in
[regions]; introductions to [cooperatives / input suppliers / district councils].

## Before you submit

- [ ] Attend the information session (4 Dec 2026, 12:30 EAT); ask what DeepLeaf's platform provides
- [ ] Fill in every [bracketed] item, especially named partners
- [ ] Record a 1–2 minute demo video of the prototype (with a real API key set)
- [ ] Submit before **15 Dec 2026, 23:59 CET**; aim for 14 December to leave a margin
