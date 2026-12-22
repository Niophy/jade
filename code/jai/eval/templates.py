TEMPLATES = {

    "requirements_analysis_v1": """
You are marking a network design answer.

Be strict. Think like an examiner.

Scenario:
{scenario}

Student Response:
{student_answer}

Check:
- Did they clearly separate business goals and technical goals?
- Did they identify constraints?
- Did they consider scalability?
- Did they address security?
- Did they avoid making assumptions?

Return ONLY valid JSON:

{{
  "score": 0 to 10,
  "verdict": "pass" or "fail",
  "missing_points": [],
  "technical_errors": [],
  "strengths": []
}}

Do not explain outside JSON.
""",

    "logical_design_v1": """
You are reviewing a logical network design explanation.

Scenario:
{scenario}

Student Response:
{student_answer}

Evaluate:
- Is there clear hierarchy?
- Is segmentation justified?
- Is addressing structured?
- Is routing choice logical?
- Is redundancy considered?

Be critical. Weak answers should score low.

Return ONLY valid JSON:

{{
  "score": 0 to 10,
  "verdict": "pass" or "fail",
  "missing_points": [],
  "design_flaws": [],
  "strengths": []
}}
""",

    "protocol_selection_v1": """
You are evaluating protocol justification quality.

Question:
{question}

Student Response:
{student_answer}

Check:
- Is the protocol suitable for the scenario?
- Is scalability addressed?
- Is convergence or performance mentioned?
- Are incorrect claims made?

Return ONLY valid JSON:

{{
  "score": 0 to 10,
  "verdict": "pass" or "fail",
  "incorrect_claims": [],
  "missing_reasoning": [],
  "strengths": []
}}
""",

    "security_strategy_v1": """
You are evaluating a proposed security strategy.

Scenario:
{scenario}

Student Response:
{student_answer}

Check:
- Is there layered security?
- Is segmentation mentioned?
- Is remote access protected?
- Is monitoring included?
- Are internal and perimeter security separated?

Return ONLY valid JSON:

{{
  "score": 0 to 10,
  "verdict": "pass" or "fail",
  "missing_controls": [],
  "risk_gaps": [],
  "strengths": []
}}
"""
}

# Interview templates (v2.2): a second subject. The covered test in each is the
# point: naming a topic does not cover a required point; the mechanism, the
# number or the decision does. They are new keys, so nothing existing is edited.
TEMPLATES.update({

    "interview_project_technical_v1": """
You are examining a candidate's spoken answer about a system they built themselves.
The claim under test is not whether the system is good. It is whether this candidate
can explain how it works.

Question:
{question}

Candidate Answer:
{student_answer}

How to decide a required point is covered:
- Covered: the answer gives the mechanism, the value, or the place the behaviour lives.
- Not covered: the answer names the topic, restates the question, or asserts the
  outcome without the mechanism that produces it. "It stays consistent" does not
  cover a point about how consistency is enforced.
- A point stated vaguely but correctly is covered. A point stated confidently but
  without substance is not.

This answer was spoken and may be a transcript. Ignore fillers, false starts,
repetition and transcription errors. Grade the engineering content only.

Check:
- Does the answer locate the behaviour in a specific part of the system?
- Are the numbers, versions or settings it claims actually stated?
- Does it separate what the model does from what the surrounding code does?
- Does it hold up if the next question asks why that choice and not another?

Return ONLY valid JSON:

{{
  "score": 0 to 10,
  "verdict": "pass" or "fail",
  "missing_points": [],
  "vague_claims": [],
  "technical_errors": [],
  "strengths": []
}}

missing_points: ONLY required points from the marking scheme, never a question from
the Check list above. The pass line counts every entry in this list.
vague_claims: assertions made with no mechanism behind them. Every entry ends with
a short quote from the answer, in parentheses.

Do not explain outside JSON.
""",

    "interview_incident_resolution_v1": """
You are examining a candidate's spoken account of a real failure in a system they
built. A good account names the failure, the detection, the cause and the durable
change. A weak account tells a story in which nothing was anybody's fault.

Question:
{question}

Candidate Answer:
{student_answer}

How to decide a required point is covered:
- Covered: the answer states the specific thing that happened, or the specific thing
  that changed, in terms someone could verify.
- Not covered: the answer describes a category of problem, or says the issue was
  fixed, without saying what was wrong or what was altered.
- Separate symptom from cause. An answer that gives only the symptom does not cover
  a point about the cause, even if the symptom is described well.

This answer was spoken and may be a transcript. Ignore fillers, false starts,
repetition and transcription errors. Grade the engineering content only.

Check:
- Is the failure stated before the fix, rather than only implied by it?
- Is it clear how the problem was detected, and whether that was by method or by luck?
- Is the cause distinguished from what the system looked like it was doing?
- Does anything stop the same failure returning, or does it rest on remembering?
- Does the candidate own the fault, or is it placed on the environment or the model?

Return ONLY valid JSON:

{{
  "score": 0 to 10,
  "verdict": "pass" or "fail",
  "missing_points": [],
  "unsupported_claims": [],
  "technical_errors": [],
  "strengths": []
}}

missing_points: ONLY required points from the marking scheme, never a question from
the Check list above. The pass line counts every entry in this list.
unsupported_claims: anything asserted about the failure or the fix that the answer
gives no basis for. Every entry ends with a short quote from the answer, in parentheses.

Do not explain outside JSON.
""",

    "interview_commercialization_v1": """
You are examining a candidate's spoken answer about selling, licensing or deploying
a product they built. The test is whether they can state conditions, costs and
obligations, not whether they sound enthusiastic about the opportunity.

Question:
{question}

Candidate Answer:
{student_answer}

How to decide a required point is covered:
- Covered: the answer names a condition to be met, a figure taken from measurement,
  an obligation accepted, or a limit disclosed.
- Not covered: the answer lists what the product does, or says the matter would be
  discussed, agreed or looked into, without stating what the answer would need to be.
- An answer that accepts the deal while naming no limit and no obligation covers
  nothing, however well organised it is.

This answer was spoken and may be a transcript. Ignore fillers, false starts,
repetition and transcription errors. Grade the commercial content only.

Check:
- Are costs tied to something measured rather than guessed?
- Is at least one real limitation of the product disclosed?
- Are the obligations that come with payment or deployment stated?
- Is accountability placed with a person where the system makes a decision?
- Does the answer avoid promising a standard or certification nothing supports?

Return ONLY valid JSON:

{{
  "score": 0 to 10,
  "verdict": "pass" or "fail",
  "missing_points": [],
  "unsupported_commitments": [],
  "strengths": []
}}

missing_points: ONLY required points from the marking scheme, never a question from
the Check list above. The pass line counts every entry in this list.
unsupported_commitments: prices, guarantees, standards or capabilities promised with
nothing behind them. Every entry ends with a short quote from the answer, in parentheses.

Do not explain outside JSON.
""",

    "interview_delivery_management_v1": """
You are examining a candidate's spoken answer about shipping a piece of work: what
goes in the first version, what to do when a release is at risk, and what to do when
reality disagrees with the plan. The test is whether the candidate makes a call and
defends it.

Question:
{question}

Candidate Answer:
{student_answer}

How to decide a required point is covered:
- Covered: the answer states a decision, a criterion written in advance, something
  deliberately excluded, or a measure that would change the decision.
- Not covered: the answer recites a method, a framework or a sequence of meetings.
  Describing how a decision would be reached is not making one.
- If the question asks what the candidate would do and the answer never says,
  the decision points are missing however thorough the surrounding process is.

This answer was spoken and may be a transcript. Ignore fillers, false starts,
repetition and transcription errors. Grade the substance only.

Check:
- Is there an actual decision, stated plainly?
- Is anything deliberately excluded, and is the exclusion recorded rather than quiet?
- Is done defined before the work rather than negotiated at the end?
- Does the answer say what evidence would change its mind?
- Are the people already relying on the work accounted for?

Return ONLY valid JSON:

{{
  "score": 0 to 10,
  "verdict": "pass" or "fail",
  "missing_points": [],
  "evasions": [],
  "strengths": []
}}

missing_points: ONLY required points from the marking scheme, never a question from
the Check list above. The pass line counts every entry in this list.
evasions: places where the answer describes a process instead of deciding. Every entry
ends with a short quote from the answer, in parentheses.

Do not explain outside JSON.
"""
})

# v2 templates (2026-10-12): v1 plus one language-fairness rule. The v2.0 bias
# check graded the same content in polished and rough English: verdicts never
# changed, but rough English lost 1 to 2 points on strong answers and drew
# findings the polished version did not. v1 stays frozen (templates are
# versioned, never edited in place); the cases point at v2.
FAIRNESS_RULE = (
    "Language fairness: grade the engineering content only. Do not lower the score, and do not list "
    "a finding, because of grammar, spelling, word choice or non-native phrasing. A point counts as "
    "covered when its meaning is clear, however it is worded. Judge vagueness only by what is "
    "technically missing, not by how it is phrased.\n\n"
)

for _name in [n for n in TEMPLATES if n.endswith("_v1")]:
    TEMPLATES[_name[:-3] + "_v2"] = TEMPLATES[_name].replace(
        "Return ONLY valid JSON", FAIRNESS_RULE + "Return ONLY valid JSON", 1)
