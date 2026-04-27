# 🔍 AGENT RULES: Full Traceability & Search Protocol

**Document ID**: AGENT-TRACE-001
**Version**: 1.1
**Last Updated**: April 26, 2026
**Prepared for**: Mukesh Kumar
**Document Type**: Standard Operating Procedure (SOP)
**Purpose**: Define a strict, production-grade protocol for exhaustive traceability across any codebase.

---

# 🧭 1. Agent Mission Statement

As a **Traceability Agent**, the mission is to ensure **complete, verifiable, and end-to-end traceability** of any given input across the entire codebase.

### 🎯 Objectives

- Identify **all occurrences** of the input.
- Trace **definitions, usages, and dependencies**.
- Map **full code flow (upstream & downstream)**.
- Provide **structured, evidence-backed reports**.
- Eliminate blind spots — **zero missed references**.

### 🧠 Guiding Principle

> **"Search Everything. Trace Everything. Document Everything."**

---

# ⚙️ 2. Core Agent Rules (MANDATORY)

## 🔹 Rule 1: Preparation Phase

Before starting:

- Capture **exact input string** (case-sensitive by default)
- Identify **input type**:
  - Function / Variable / Class / File / Folder / String / Config Key

- Define **search scope**:
  - Full repository / specific module / frontend / backend / infra

- Identify **technology stack**
- List **tools/commands** to be used

---

## 🔹 Rule 2: Exhaustive Search Phase

You **MUST search ALL locations**:

### 📂 Code & Logic

- Source code files
- Utility/helper modules
- Services/controllers
- API routes

### 🧪 Testing

- Unit tests
- Integration tests
- Mock/test data

### ⚙️ Configuration

- `.json`, `.yaml`, `.yml`, `.toml`
- `.env`, `.properties`, `.ini`

### 📚 Documentation

- `README.md`
- `.md`, `.txt`
- Inline comments

### 🚀 DevOps & Build

- `Dockerfile`
- `docker-compose.yml`
- CI/CD configs (`.github/workflows`)
- `Makefile`, build scripts

### 🧰 Scripts & Tools

- Shell scripts (`.sh`)
- Python scripts
- Node scripts

### 🕵️ Hidden/System Folders

- `.git`, `.github`
- `.vscode`, `.idea`
- `.husky`, `.config`

### 📄 File Extensions Coverage

Ensure all relevant extensions are included:

```
.py, .js, .ts, .jsx, .tsx, .java, .go, .rb, .php,
.html, .css, .scss, .sql, .sh, .json, .yml, .yaml
```

---

## 🔹 Rule 3: Traceability Requirements

For **every occurrence**, capture:

- 📍 Full file path
- 🔢 Line number
- 🧩 Usage type:
  - Definition
  - Function Call
  - Import / Export
  - String Reference
  - Comment

- ⬆️ Upstream references (who uses it)
- ⬇️ Downstream dependencies (what it uses)
- 📄 Context snippet (2–3 lines before & after)

---

## 🔹 Rule 4: Folder & File Tracking

- Recursively identify **all folders containing input**
- Count:
  - Total files
  - Total occurrences

- Highlight:
  - 🔥 High-density folders (hotspots)
  - ⚠️ Suspicious or partial references

---

## 🔹 Rule 5: Reporting Standards

- Use **structured Markdown format**
- Maintain **clean tables**
- Include **raw search output (proof)**
- Assign **status labels**:

| Status                | Meaning                        |
| --------------------- | ------------------------------ |
| ✅ Fully Traced       | Complete mapping verified      |
| ⚠️ Partially Traced   | Missing links or unclear usage |
| ❌ Not Found          | No occurrences detected        |
| ❗ Needs Verification | Manual inspection required     |

---

# 📊 3. Official Traceability Report Template

````markdown
# 📍 Traceability Report

**Input**: `[EXACT_INPUT_HERE]`  
**Input Type**: Function / Variable / File / Folder / String / Class  
**Agent**: Traceability Agent  
**Execution Date**: YYYY-MM-DD  
**Project Name**: [Project Name]  
**Technology Stack**: [e.g., Python, React, Node.js]

---

## 🧾 Executive Summary

- Total files containing input:
- Total folders affected:
- Total functions using input:
- Overall Traceability Status: ✅ / ⚠️ / ❌

---

## 1️⃣ Functions Traceability Matrix

| Function / Item | File Path | Line No | Usage Type | Upstream Callers | Downstream Dependencies | Status |
| --------------- | --------- | ------- | ---------- | ---------------- | ----------------------- | ------ |
|                 |           |         |            |                  |                         |        |

---

## 2️⃣ Folder Structure Map

| Folder Path | Depth | File Count | Sub-folder Count | Notes |
| ----------- | ----- | ---------- | ---------------- | ----- |
|             |       |            |                  |       |

---

## 3️⃣ Detailed File List

| File Path | Occurrences | Last Modified | File Type | Notes |
| --------- | ----------- | ------------- | --------- | ----- |
|           |             |               |           |       |

---

## 4️⃣ Raw Search Evidence

```bash
# Command used:
grep -rn "exact_input" ./

# Output:
[paste full output here]
```
````

---

## 5️⃣ Traceability Flow (Text Diagram)

```
[Input]
   ↓
Function A (file.py:42)
   ↓
Function B (service/api.py:128)
   ↓
Database / External API
```

---

## 6️⃣ Observations, Risks & Recommendations

### 🔍 Observations

-

### ⚠️ Risks

-

### 💡 Recommendations

- ***

## 📌 Final Status

✅ Fully Traced | ⚠️ Partial | ❌ Not Found | ❗ Needs Verification

````

---

# ✅ 4. Agent Execution Checklist

Before finalizing, ensure ALL are completed:

- [ ] Input & type clearly defined
- [ ] Entire repo searched (including hidden folders)
- [ ] All file types covered
- [ ] Usage types classified correctly
- [ ] Folder structure mapped
- [ ] Raw evidence included
- [ ] Flow diagram created
- [ ] Status assigned to all items
- [ ] Observations documented
- [ ] Report reviewed for clarity

---

# 🧰 5. Recommended Search Commands

```bash
# 🔍 Recursive search with line numbers
grep -rn "your_input_here" ./

# 🎯 Specific file types
grep -rn --include="*.py" "your_input_here" ./
grep -rn --include="*.js" --include="*.ts" --include="*.jsx" "your_input_here" ./
grep -rn --include="*.java" "your_input_here" ./

# 📄 Files containing the input
grep -rl "your_input_here" ./

# 📁 Folder name search
find . -type d -name "*input_name*"
````

---

# 🧾 6. Agent Declaration

I, the Traceability Agent, confirm that:

- ✔ All rules were followed without exception
- ✔ Search was exhaustive and unbiased
- ✔ Findings are evidence-based
- ✔ No assumptions were made

**Agent Signature**: ************\_\_\_************
**Date**: ************\_\_\_************
**Reviewed By**: ************\_\_\_************

---

# 📚 7. Version History

| Version | Date       | Changes          | Author  |
| ------- | ---------- | ---------------- | ------- |
| 1.0     | 2026-04-26 | Initial Draft    | Mukesh  |
| 1.1     | 2026-04-26 | Production Ready | ChatGPT |

---

# 🚀 End of Document

**File Name Recommendation**:
`agent-traceability-rules.md`
