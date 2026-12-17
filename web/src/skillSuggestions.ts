// Use known skill patterns to propose skills from resume text. The profile editor lets the user
// verify suggestions before saving.
import type { Data } from "./api";
import { matchingSkills } from "./localMatch";

// Suggest evidence for review only. Product names alone do not establish
// customer contact or support responsibilities.
const rules: [string, RegExp][] = [
  [
    "Customer Service",
    /\b(?:customer (?:service|support)|(?:helped|assisted|supported|trained)\s+(?:\w+ ){0,4}(?:end[ -]?users|customers|clients)|(?:support|assistance|training) (?:to|for) (?:\w+ ){0,4}(?:end[ -]?users|customers|clients))\b/i,
  ],
  [
    "Help Desk",
    /\b(?:help[ -]?desk|service[ -]?desk|(?:tier|level)[ -]?(?:1|one|i) (?:IT |technical )?support|support tickets?|technical support (?:to|for) (?:\w+ ){0,4}end[ -]?users)\b/i,
  ],
  ["Service Desk", /\b(?:help[ -]?desk|service[ -]?desk|support tickets?)\b/i],
  [
    "Ticketing",
    /\b(?:ticketing|(?:support|help[ -]?desk|service[ -]?desk|jira|IT) tickets?|ticket (?:management|assignment|queues?|resolution)|(?:resolved|triaged|handled|managed) tickets?)\b/i,
  ],
  [
    "Desktop Support",
    /\b(?:technical support|supported|troubleshot|repaired).{0,140}\b(?:desktops?|laptops?|workstations?)\b/i,
  ],
  ["Jira", /\bjira\b/i],
  ["OpenVPN", /\bopenvpn\b/i],
  ["VPN", /\b(?:vpns?|virtual private networks?)\b/i],
  ["Firewalls", /\bfirewalls?\b/i],
  ["VLAN", /\bvlans?\b/i],
];

export function skillSuggestions(profile: Data) {
  const keys = matchingSkills(profile.skills);
  const lines = [
    profile.experience,
    profile.projects,
    profile.summary,
    profile.federal,
    ...(profile.roles || []).flatMap((r: Data) => [r.title, r.description]),
  ]
    .join("\n")
    .split(/\n/)
    .map((x) => x.trim().replace(/^[•*-]\s*/, ""));
  return rules.flatMap(([skill, pattern]) => {
    if (keys.has(skill.toLowerCase())) return [];
    const evidence = lines.find((x) => pattern.test(x));
    return evidence ? [{ skill, evidence }] : [];
  });
}
