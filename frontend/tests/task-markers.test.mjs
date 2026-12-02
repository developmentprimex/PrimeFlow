import assert from "node:assert/strict"
import { test } from "node:test"
import { taskMarkers as markers } from "./helpers/task-markers.mjs"

test("two symbols can be selected, removed and replaced without accepting a third", () => {
  let value = markers.toggleTaskMarker(null, "CLIENT_URGENT")
  value = markers.toggleTaskMarker(value, "M3")
  assert.equal(value, "CLIENT_URGENT,M3")
  assert.equal(markers.toggleTaskMarker(value, "KA"), value)
  value = markers.toggleTaskMarker(value, "M3")
  assert.equal(value, "CLIENT_URGENT")
  value = markers.toggleTaskMarker(value, "KA")
  assert.equal(value, "CLIENT_URGENT,KA")
  assert.equal(markers.toggleTaskMarker("KA", "KA"), null)
})

test("existing and combined symbols retain their order and GA attribution", () => {
  assert.equal(markers.taskMarkerLabel("CLIENT_URGENT"), "!!!")
  assert.equal(markers.taskMarkerLabel("CLIENT_URGENT,M3"), "!!! + M3")
  assert.equal(markers.taskMarkerLabel("M3,CLIENT_URGENT", true), "(M3 + !!!)")
  assert.equal(markers.taskMarkerLabel(null), "")
  assert.equal(markers.taskMarkerLabel("__none__"), "")
})

test("only the delivery symbols can make the daily delivery column visible", () => {
  for (const value of ["M2", "M2_M3", "M3", "FLAG,M3", "M2,QUESTION"]) {
    assert.equal(markers.hasDeliveryMarker(value), true, value)
  }
  for (const value of [undefined, null, "", "FLAG", "KA,QUESTION", "M30"]) {
    assert.equal(markers.hasDeliveryMarker(value), false, value)
  }
})
