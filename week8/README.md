# Week 8 - Give Your Intent a Schema

Student ID (last four digits): 4919

Assigned IPv4 block: 10.19.0.0/16

## G1 - Model Your Intent

The wic2005-intent.yang module defines the structure and validation rules for my network intent, which contains six VLANs and five ACL entries.

The model uses range, pattern, length, min-elements, must and when statements to enforce the configuration requirements. It also imports ietf-inet-types for IPv4 prefixes and port numbers.

The module passed the pyang strict validation check.

## G2 - Validation Gate

The validate.py script converts YAML into RFC 7951 JSON and uses yanglint to validate it against the YANG model.

The sync.py script calls validate() before creating a plan, authenticating or contacting the API. The previous Python validation rules were removed.

A valid intent produced 12 planned changes. All changes were successfully applied and verified. The second execution produced zero changes, demonstrating idempotency.

## G3 - Test Results

A total of 17 test cases were created, consisting of one valid intent and 16 invalid intents.

All tests behaved as expected. Invalid configurations were rejected before any API communication, even when authentication credentials were unavailable.

Evidence:
- evidence/tests.txt
- evidence/gate.txt

## G4 - Model Evolution

Revision 1 was preserved in old/wic2005-intent.yang.

Revision 2 introduced an optional Boolean log field for ACL entries, with a default value of false. The compatibility check passed, and all 17 existing tests continued to behave as expected.

A breaking change was introduced in a scratch copy by making the log field mandatory. Pyang rejected this change because a mandatory node was illegally added.

Evidence:
- evidence/update.txt

## G5 - Discussion

### 1. Which rules could you not express in YANG, or only awkwardly? Where should they live instead, and why?

Checking whether all host bits in an IPv4 network prefix are zero is difficult to express using ordinary YANG patterns and XPath constraints.

In my experiment, the prefix 10.19.40.5/24 passed YANG validation, but the lab API rejected it with HTTP 422 because it was not a valid network address in CIDR form.

Although my model checks the IPv4 format and assigned address block, it does not fully enforce network-address alignment. This additional semantic check should remain at the API or application validation layer, where IP address libraries can perform the calculation accurately.

### 2. How would one model shared by the whole class express addresses from the owner's block?

Instead of hardcoding 10.19.0.0/16, a shared model could contain an owner identifier and an assigned network prefix.

The assigned prefix should come from a trusted student allocation record. The system could then check whether each ACL source and destination belongs to that owner's network.

For the fixed /16 allocation scheme, a YANG must statement could compare the address prefix with the owner's assigned block. More general subnet membership checks could be performed at the application layer.

This allows all students to use the same model without modifying its address pattern individually.

### 3. In Week 7's lab API, which data would be config false if it had a YANG model?

Three examples are:

- Automatically generated ACL entry IDs.
- Device model information reported by the inventory service.
- Audit records generated when configuration changes are performed.

These values are supplied by the system rather than directly configured through the network intent.

### 4. If the API validated against your model, what would a 422 response tell the client that it cannot now?

The API could return more structured and precise validation information, including the exact YANG data path, the invalid value and the constraint that was violated.

For example, VLAN 4095 violates the allowed range of 2 to 4094 at the VLAN ID leaf.

This would help the client identify the exact configuration field that needs correction instead of relying only on a general error message.

### 5. Which change in G4 would break your sync.py or another client, and why did your change not break it?

Making the new log field mandatory would break existing intent files because they do not contain this field. The validation gate in sync.py would reject them before synchronization.

My actual revision added log as an optional Boolean field with a default value of false. Therefore, existing configurations remain valid without modification.

Pyang confirmed that the actual revision was backward compatible, while the scratch version containing the mandatory field was rejected.

The new field demonstrates schema evolution only; actual ACL logging is not implemented by the existing API.

### 6. Is a measured round-trip time configuration or state? How is it marked in YANG, and which NMDA datastore would contain it?

Round-trip time is operational state because it is measured by the system rather than configured by the user.

It can be represented in YANG using a leaf with config false, an appropriate numeric type and a unit such as milliseconds.

Under NMDA, the measured value would be read from the operational datastore, which contains operational state together with configuration currently in use.

