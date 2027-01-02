import Spec
namespace Store.Proofs
open Store
theorem at_least_one_proof : at_least_one := by
  intro size
  unfold kept
  split
  · omega
  · omega
end Store.Proofs
