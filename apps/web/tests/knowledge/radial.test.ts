import { test } from "node:test";
import assert from "node:assert/strict";
import { indexTopics } from "../../features/knowledge/topics/curated-index";
import { radial, branchCards } from "../../features/knowledge/topics/radial";

const index=indexTopics([{id:"root",occurrenceId:"r",children:[
  {id:"shared",occurrenceId:"a"},
  {id:"group",occurrenceId:"g",children:[{id:"shared",occurrenceId:"b"}]},
  {id:"hidden",occurrenceId:"h",enabled:false}
]}]);
test("highlight follows occurrence ancestry and subtree, excluding siblings",()=>{
  const plot=radial(index,null);
  assert.deepEqual(plot.highlight("g").map(m=>m.key),["r","g","b"]);
  assert.deepEqual(plot.highlight("a").map(m=>m.key),["r","a"]);
  assert.equal(plot.marks.length,4);
});
test("cards deduplicate in scope and preserve the chosen branch",()=>{
  assert.deepEqual(branchCards(index,radial(index,null).marks).map(m=>m.key),["a"]);
  const plot=radial(index,"g");
  assert.deepEqual(branchCards(index,plot.marks).map(m=>m.key),["b"]);
  assert.deepEqual(plot.first,["b"]);
  assert.match(plot.marks[0].line,/A/);
  assert.doesNotMatch(plot.marks[0].hit,/NaN|Infinity/);
});
test("an empty tree has no marks",()=>assert.deepEqual(radial(indexTopics([]),null).marks,[]));
