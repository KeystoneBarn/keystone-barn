// Run: node backend/scripts/test_horse_facts.mjs
import assert from "node:assert";
import { ageAndBirth, colorOf, diagnoses, heightOf, registeredName, short } from "../../src/horseFacts.js";
assert.equal(short("German Sport Horse (Deutsches Sportpferd), RPSI. By pedigree, Hanoverian"), "German Sport Horse");
assert.equal(short("Solid Paint-Bred (Quarter Horse sire, Paint dam)"), "Solid Paint-Bred");
assert.equal(short("Unknown"), null);
assert.equal(short("17.2h"), "17.2h");
assert.equal(colorOf("passport (Fuchs = chestnut) and bill of sale say chestnut; **USEF says bay.** Consider"), "Chestnut");
assert.deepEqual(["Dark Bay", "Red Dun", "Grullo, solid pattern", "Chestnut (rød)", "Dun"].map(colorOf), ["Dark Bay", "Red Dun", "Grullo", "Chestnut", "Dun"]);
assert.equal(registeredName("Tamarinde (as listed on her Tammy: Coggins ([https://x.y](https://x.y)); not verified)"), "Tamarinde");
assert.equal(registeredName("Skikkild's De' Nozzo"), "Skikkild's De' Nozzo");
assert.deepEqual(diagnoses("Unknown; no chronic condition confirmed in reviewed records"), []);
assert.deepEqual(diagnoses("None"), []);
assert.deepEqual(diagnoses("ACTH intermediate (112, high), Low heel bones LF & RF (since 2/27/26)"), ["ACTH intermediate (112, high)", "Low heel bones LF & RF (since 2/27/26)"]);
assert.equal(ageAndBirth("2015-05-20", new Date(2026, 11, 24)), "11 yrs, born May 20, 2015");
assert.equal(ageAndBirth("2015-05-20", new Date(2026, 4, 19)), "10 yrs, born May 20, 2015");
assert.equal(ageAndBirth(undefined), null);
assert.deepEqual(["17.2h", "14.1 hh (measured Oct 2026)", "15 hands", "13.3", "Unknown", undefined, "142 cm"].map(heightOf), ["17.2 hands", "14.1 hands", "15 hands", "13.3 hands", null, null, null]);
console.log("horse facts: all good");
