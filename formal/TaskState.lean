/-- Lifecycle states enforced by `store.py` and the SQLite schema. -/
inductive TaskStatus : Type
  | new
  | open
  | draftReady
  | done
  deriving DecidableEq, Repr

/-- Routes used when a task leaves the unprocessed `new` state. -/
inductive TaskRoute : Type
  | agent
  | human
  deriving DecidableEq, Repr

/-- State-changing transitions permitted by `Store.update_task`. -/
inductive CanMove : TaskStatus → TaskStatus → Prop
  | newToOpen : CanMove .new .open
  | newToDraftReady : CanMove .new .draftReady
  | openToDone : CanMove .open .done
  | draftReadyToOpen : CanMove .draftReady .open
  | draftReadyToDone : CanMove .draftReady .done

def RouteInvariant (status : TaskStatus) (route : Option TaskRoute) : Prop :=
  match status, route with
  | .new, none => True
  | .new, some _ => False
  | _, none => False
  | _, some _ => True

/-- `new` has no assigned route; every routed state must have a declared route. -/
theorem new_has_no_route (route : Option TaskRoute)
    (h : RouteInvariant .new route) : route = none := by
  cases route <;> simp [RouteInvariant] at h ⊢

/-- Once done, a task has no state-changing outgoing transition. -/
theorem done_has_no_outgoing_transition (next : TaskStatus)
    (h : CanMove .done next) : False := by
  cases h
