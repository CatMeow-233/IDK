namespace Store
def kept (size : Nat) : Nat := if size % 4294967296 < 2 then 1 else size
def at_least_one : Prop := ∀ size : Nat, 1 ≤ kept size
end Store
