# Rubric for judging an explanation

An explanation passes only if it meets all five criteria. Each one is a yes/no question.

1. **Right finding.** It names the column that failed and describes the check that failed. Naming a different column is a fail.
2. **The number.** It gives the measured value that caused the failure, and the value matches the finding: a share, a PSI, or a ratio. A missing or wrong number is a fail.
3. **Plausible cause.** The cause it gives fits the kind of failure, and it does not invent facts that contradict the data dictionary. For example, calling a count of people "dollars", or a rise "a drop", is a fail. Overclaiming, such as declaring tampering from one statistic, is also a fail.
4. **Supported by the dictionary.** It cites at least one passage. Every quote appears word for word on the cited page, and at least one quote is about the rule that failed.
5. **Plain language.** A data owner who doesn't write code can read it: no raw parameter names, no chunk ids in the prose, and sentences of normal length.
