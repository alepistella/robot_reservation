# Security policy

## Supported versions

The latest released version of the packages of this repository receives corrections. Earlier versions do not.

## Reporting a vulnerability

Report a vulnerability privately, through the private vulnerability reporting of the repository on GitHub (tab Security, "Report a vulnerability"). Do not open a public issue for it.

Give what is needed to reproduce it: the version, the configuration, the steps, and what an attacker gains.

## What happens next

| Step | Time from the report |
|---|---|
| Acknowledgement of the report | 7 days |
| Assessment, with a first answer on severity and plan | 30 days |
| Correction released, or a written reason why none will be | 90 days |

The report stays private until a correction is released or the 90 days have passed, whichever comes first; the reporter is credited in the release notes unless they ask otherwise.

## Scope

The reservation is for agents that cooperate, on a trusted network. It carries no authentication: who reaches the topics of the robot can command it, with or without a reservation. That is the design, and it is written in the README.

In scope: an agent that uses only its channel and still commands the robot out of its turn, a request that ends the node, a stop that does not pass.
