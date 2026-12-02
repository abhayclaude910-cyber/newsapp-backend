# How we rate sources

This text becomes the in-app "How we rate" page. Ratings are a starting draft and the
owner reviews every row in the source CSVs before launch.

## 1. Bias (7 steps, Far Left to Far Right)

Only for sources whose home country is one of: **US, UK, Canada, Australia, India**.
Left/right means different things in each country, so a source is rated against the
politics of **its own country**.

| Code | Label | Meaning |
|---|---|---|
| `FL` | Far Left    | Activist or campaigning left; news written to push a cause |
| `L`  | Left        | Clear, steady support for left/progressive parties and positions |
| `LL` | Lean Left   | News mostly straight; opinion and story choice lean left |
| `C`  | Center      | No steady lean, or both sides given equal weight (wires, public data) |
| `LR` | Lean Right  | News mostly straight; opinion and story choice lean right |
| `R`  | Right       | Clear, steady support for right/conservative parties and positions |
| `FR` | Far Right   | Activist or campaigning right; news written to push a cause |
| `-`  | Not rated   | Source from a non-rated country, or an official (primary) source |

India note: in India the scale is read as **opposition-leaning (left side) vs
government/BJP-leaning (right side)**, because the usual left/right split does not fit.

What we look at: word choice in headlines, which stories are covered or skipped,
the opinion section, endorsements, and public ratings by independent groups.

**Story bar:** FL+L+LL count as Left, C as Center, LR+R+FR as Right.

**Bias bar colours:** the user picks US style (blue = left, red = right) or
international style (red = left, blue = right). International style is the default
outside the US.

## 2. Factuality (5 steps, every source)

| Code | Label | Meaning |
|---|---|---|
| `VH` | Very High | Wire services, public data, very strong correction record |
| `H`  | High      | Rarely fails fact checks, corrects errors openly |
| `M`  | Mixed     | Some failed fact checks, or heavy opinion mixed into news |
| `L`  | Low       | Often fails fact checks |
| `VL` | Very Low  | Regular conspiracy or propaganda content |

## 3. Owner type (every source)

| Code | Meaning |
|---|---|
| `corporate`      | Owned by a listed or large media company |
| `conglomerate`   | Part of a big group whose main business is not news (Disney, Reliance, Alibaba) |
| `private_equity` | Owned by an investment fund (Alden, Apollo) |
| `telecom`        | Owned by a phone/cable company (Comcast, Bell) |
| `billionaire`    | Owned by one very rich person or family (shown as "Individual") |
| `independent`    | Small or privately held, not part of a big group |
| `nonprofit`      | Run by a foundation, trust or non-profit |
| `cooperative`    | Owned by its member publishers (AP, Kyodo, ANSA) |
| `public`         | Public broadcaster with legal independence (BBC, CBC, ABC AU, NPR) |
| `state`          | Controlled by a government (RT, CGTN, Xinhua, Press TV) |
| `official`       | A government or international body itself — a **primary source** |

Owner names are checked against Wikidata (property P127 "owned by").

## 4. Primary sources

Official bodies (governments, parliaments, courts, central banks, UN, WHO, EU…) are
listed as **primary sources**. They have no bias rating, are shown in the story's
"Primary Sources" row, and can be filtered with the "Primary Sources" chip.

## 5. Regions where bias is not rated

The story bar shows instead:
- **Local vs international** coverage
- **Owner type** split (state / public / corporate / independent…)

## 6. Corrections

Every source page has a "Suggest a correction" button. Requests are stored, reviewed,
and the change date is shown on the source page.
