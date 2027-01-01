import Spec
open Store
def main : IO Unit := do
  for size in [0, 1, 2, 4096, 4294967296, 21474836480] do
    IO.println s!"{size} {kept size}"
