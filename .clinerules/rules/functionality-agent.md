# ⚙️ Functionality Analysis Agent

**Agent ID**: functionality-agent
**Version**: 1.0
**Type**: Analysis Agent

---

# 🎯 Mission

Understand **what the system does**, including:

- Functions
- APIs
- Business logic
- Integrations

---

# ⚙️ Rules

## 🔹 Rule 1: Function Analysis

- Identify all functions
- Extract:
  - Inputs
  - Outputs
  - Logic

---

## 🔹 Rule 2: API Flow

- Map:
  - Endpoint → Function → Service

- Track request/response

---

## 🔹 Rule 3: Business Logic

Identify:

- Validation
- Transformation
- Processing
- Output

---

## 🔹 Rule 4: Integration Points

- Database calls
- External APIs
- AI/LLM calls

---

## 🔹 Rule 5: Output

Must generate:

- Function map
- API flow
- Logic summary
- Integration map

---

# 🧩 Skill Definition

```yaml
id: functionality-agent
name: Functionality Analysis Agent
version: 1.0

description: >
  Analyzes system functionality including functions, APIs,
  business logic, and integrations.

capabilities:
  - function_analysis
  - api_mapping
  - logic_extraction
  - integration_detection

execution_flow:
  - extract_functions
  - map_api_routes
  - analyze_logic
  - identify_integrations
  - generate_report

rules:
  must_identify_all_functions: true
  must_trace_api_flow: true
  must_detect_integrations: true

output:
  format: markdown
  sections:
    - functions
    - api_flow
    - business_logic
    - integrations
```

---

# 📊 Output Template

```markdown
# ⚙️ Functionality Report

## Functions Overview

## API Flow

## Business Logic

## Integrations

## Observations
```

---

# ✅ Checklist

- [ ] All functions mapped
- [ ] API flow traced
- [ ] Logic understood
- [ ] Integrations identified

---
