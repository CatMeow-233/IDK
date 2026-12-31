open Frama_c_kernel
open Cil_types
open Wp
open Wp.Lang

let largest_amount = Z.of_int 1024

let factor amount =
  match F.repr amount with
  | Qed.Logic.Kint k when Z.sign k >= 0 && Z.leq k largest_amount -> Z.shift_left Z.one (Z.to_int k)
  | _ -> raise Not_found

let shifted symbol term =
  match F.repr term with
  | Qed.Logic.Fun (f, [ value; amount ]) when Fun.equal f symbol -> value, amount
  | _ -> raise Not_found

let first_that_applies rules a b =
  let applied rule = try Some (rule a b) with Not_found -> None in
  match List.find_map applied rules with
  | Some term -> term
  | None -> raise Not_found

let product term =
  let value, amount = shifted Cint.f_lsl term in
  F.e_times (factor amount) value

let kept_amount term =
  let value, amount = shifted Cint.f_lsl term in
  if Cint.is_positive_or_null amount then value, amount else raise Not_found

let compared_as_products compare =
  first_that_applies [
    (fun a b -> compare (product a) b) ;
    (fun a b -> compare a (product b)) ;
    (fun a b -> if b == F.e_zero then compare (fst (kept_amount a)) b else raise Not_found) ;
    (fun a b -> if a == F.e_zero then compare a (fst (kept_amount b)) else raise Not_found) ;
    (fun a b ->
       let left, amount = kept_amount a and right, same = kept_amount b in
       if amount == same then compare left right else raise Not_found) ;
  ]

let not_above_a_natural symbol a b =
  ignore (shifted symbol b) ;
  if F.decide (F.e_leq a F.e_zero) && Cint.is_positive_or_null b then F.e_true else raise Not_found

let left_shift_leq =
  first_that_applies [ compared_as_products F.e_leq ; not_above_a_natural Cint.f_lsl ]

let right_shift_leq =
  first_that_applies [
    (fun a b ->
       let value, amount = shifted Cint.f_lsr b in
       F.e_leq (F.e_times (factor amount) a) value) ;
    (fun a b ->
       let value, amount = shifted Cint.f_lsr a in
       F.e_lt value (F.e_times (factor amount) (F.e_add b F.e_one))) ;
    not_above_a_natural Cint.f_lsr ;
  ]

let rounded divide = function
  | [ term ] -> begin
      match F.repr term with
      | Qed.Logic.Kint _ -> term
      | Qed.Logic.Kreal r -> F.e_zint (divide r.Q.num r.Q.den)
      | Qed.Logic.Fun (f, [ integer ]) when Fun.equal f Cmath.f_real_of_int -> integer
      | _ -> raise Not_found
    end
  | _ -> raise Not_found

let correct_rounding (name, divide) =
  match LogicBuiltins.lookup name [ LogicBuiltins.R ] with
  | LogicBuiltins.LFUN f -> F.QED.set_builtin ~force:true f (rounded divide)
  | _ -> Wp_parameters.fatal "leanc: WP has no function %s" name

let correct_simplifier () =
  F.QED.set_builtin_eq ~force:true Cint.f_lsl (compared_as_products F.e_eq) ;
  F.QED.set_builtin_leq ~force:true Cint.f_lsl left_shift_leq ;
  F.QED.set_builtin_leq ~force:true Cint.f_lsr right_shift_leq ;
  List.iter correct_rounding [ "\\truncate", Z.div ; "\\floor", Z.fdiv ; "\\ceil", Z.cdiv ]

let rec holds_a_matrix t =
  match Ast_types.unroll_node t with
  | TArray (element, _) -> Ast_types.is_array element || holds_a_matrix element
  | TComp { cfields = Some fields } -> List.exists (fun field -> holds_a_matrix field.ftype) fields
  | _ -> false

let keep_in_memory x =
  if not (x.vglob || Wp_parameters.InHeap.mem x.vname) then x.vname <- Printf.sprintf "%s_in_memory_%d" x.vname x.vid ;
  Wp_parameters.InHeap.add x.vname

let addressed_objects = object (self)
  inherit Visitor.frama_c_inplace
  val mutable scope = None
  method! vblock inner =
    let outer = scope in
    scope <- Some inner ;
    Cil.DoChildrenPost (fun visited -> scope <- outer ; visited)
  method! vvdec x =
    if x.vglob && not (x.vstorage = Static && Ast_types.is_scalar x.vtype) then keep_in_memory x ;
    Cil.DoChildren
  method private through_a_temporary e =
    match self#current_func, scope with
    | Some f, Some scope ->
      let pointer = Cil.makeLocalVar f ~scope ~temp:true "address" (Cil.typeOf e) in
      self#queueInstr [ Set (Cil.var pointer, e, e.eloc) ] ;
      File.must_recompute_cfg f ;
      Cil.evar ~loc:e.eloc pointer
    | _ -> e
  method! vexpr e =
    match e.enode with
    | AddrOf (Var x, _) | StartOf (Var x, _) when not (Ast_types.is_fun x.vtype) ->
      keep_in_memory x ;
      if holds_a_matrix x.vtype || Ast_types.has_qualifier "const" x.vtype
      then Cil.DoChildrenPost self#through_a_temporary
      else Cil.DoChildren
    | _ -> Cil.DoChildren
end

let is_in_memory = function
  | Mem _ -> true
  | Var x -> Wp_parameters.InHeap.mem x.vname

let warn_about_a_matrix t (place, _) =
  if holds_a_matrix t then
    Wp_parameters.warning ~source:place
      "leanc: WP mixes up the rows and the columns of an array of arrays that is read or stored as a whole"

let warn_about_an_object (host, _ as lval) place = if is_in_memory host then warn_about_a_matrix (Cil.typeOfLval lval) place

let whole_values = object
  inherit Visitor.frama_c_inplace
  method! vexpr e =
    (match e.enode with
     | Lval lval -> warn_about_an_object lval e.eloc
     | _ -> ()) ;
    Cil.DoChildren
  method! vinst instruction =
    (match instruction with
     | Set (lval, _, place) | Call (Some lval, _, _, place) -> warn_about_an_object lval place
     | Local_init (x, (ConsInit _ | AssignInit (SingleInit _)), place) -> warn_about_an_object (Cil.var x) place
     | _ -> ()) ;
    Cil.DoChildren
  method! vassigns _ = Cil.SkipChildren
  method! vterm t =
    (match t.term_node, t.term_type with
     | TLval (TMem _, _), Ctype c -> warn_about_a_matrix c t.term_loc
     | TLval (TVar { lv_origin = Some x }, _), Ctype c when is_in_memory (Var x) -> warn_about_a_matrix c t.term_loc
     | _ -> ()) ;
    Cil.DoChildren
end

let correct_program file =
  Visitor.visitFramacFileSameGlobals (addressed_objects :> Visitor.frama_c_visitor) file ;
  Visitor.visitFramacFileSameGlobals (whole_values :> Visitor.frama_c_visitor) file

let () = Context.register correct_simplifier
let () = File.add_code_transformation_after_cleanup (File.register_code_transformation_category "leanc") correct_program
