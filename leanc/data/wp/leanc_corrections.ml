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

let warn (place, _) problem = Wp_parameters.warning ~source:place "leanc: %s" problem

let rec holds_a_matrix t =
  match Ast_types.unroll_node t with
  | TArray (element, _) -> Ast_types.is_array element || holds_a_matrix element
  | TComp { cfields = Some fields } -> List.exists (fun field -> holds_a_matrix field.ftype) fields
  | _ -> false

let keep_in_memory x =
  if not (x.vglob || Wp_parameters.InHeap.mem x.vname) then x.vname <- Printf.sprintf "%s_in_memory_%d" x.vname x.vid ;
  Wp_parameters.InHeap.add x.vname

let emitter = Emitter.create "leanc" [ Emitter.Code_annot ] ~correctness:[] ~tuning:[]

let is_no_object_before f x =
  if not x.vformal then
    let address = Logic_utils.expr_to_term (Cil.mkAddrOf ~loc:x.vdecl (Cil.var x)) in
    let is_none = Logic_const.(toplevel_predicate ~kind:Admit (pnot (pobject_pointer (pre_label, address)))) in
    Annotations.add_code_annot emitter ~kf:(Globals.Functions.get f.svar) (List.hd f.sbody.bstmts)
      (Logic_const.new_code_annotation (AAssert ([], is_none)))

let addressed_objects = object (self)
  inherit Visitor.frama_c_inplace
  val mutable scope = None
  val mutable opened = []
  val mutable skipped = []
  val mutable addressed = []
  method! vfunc _ =
    skipped <- [] ;
    addressed <- [] ;
    Cil.DoChildren
  method private forget_the_variables f s =
    match s.skind with
    | Return (result, place) when addressed <> [] ->
      let held e =
        let result = Cil.makeLocalVar f ~temp:true "result" (Cil.typeOf e) in
        self#queueInstr [ Set (Cil.var result, e, e.eloc) ] ;
        Cil.evar ~loc:e.eloc result in
      let result = Option.map held result in
      let asm_outputs = List.map (fun x -> None, "=m", Cil.var x) addressed in
      let inner, others = List.partition (fun x -> List.exists (fun block -> List.memq x block.blocals) skipped) addressed in
      List.iter (fun x ->
          warn x.vdecl
            "WP does not see that a default label jumps past the start of the block that declares this variable; declare it before the switch, \
             or in braces of its own behind the label")
        inner ;
      List.iter (is_no_object_before f) others ;
      self#queueInstr [ Asm ([], [ "" ], Some { asm_outputs ; asm_inputs = [] ; asm_clobbers = [] ; asm_gotos = [] }, place) ] ;
      File.must_recompute_cfg f ;
      s.skind <- Return (result, place) ;
      s
    | _ -> s
  method! vstmt_aux s =
    if List.exists (function Default _ -> true | _ -> false) s.labels then skipped <- opened @ skipped ;
    match self#current_func, s.skind with
    | Some f, Return _ -> Cil.DoChildrenPost (self#forget_the_variables f)
    | _ -> Cil.DoChildren
  method! vblock inner =
    let outer = scope and around = opened in
    (match self#current_stmt with
     | Some { skind = Switch _ } -> opened <- [ inner ]
     | _ -> scope <- Some inner ; opened <- inner :: opened) ;
    Cil.DoChildrenPost (fun visited -> scope <- outer ; opened <- around ; visited)
  method! vvdec x =
    if x.vglob && (x.vaddrof || not (x.vstorage = Static && Ast_types.is_scalar x.vtype)) then keep_in_memory x ;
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
      if not (x.vglob || List.memq x addressed) then addressed <- x :: addressed ;
      if holds_a_matrix x.vtype || Ast_types.has_qualifier "const" x.vtype
      then Cil.DoChildrenPost self#through_a_temporary
      else Cil.DoChildren
    | _ -> Cil.DoChildren
end

let is_in_memory = function
  | Mem _ -> true
  | Var x -> Wp_parameters.InHeap.mem x.vname

let warn_about_a_matrix t place =
  if holds_a_matrix t then
    warn place
      "WP mixes up the rows and the columns of an array of arrays that is read or stored as a whole; read or copy its cells one by one, \
       for example g->m[i][j]"

let warn_about_an_object (host, _ as lval) place = if is_in_memory host then warn_about_a_matrix (Cil.typeOfLval lval) place

let whole_values = object
  inherit Visitor.frama_c_inplace
  method! vexpr e =
    match e.enode with
    | Lval lval -> warn_about_an_object lval e.eloc ; Cil.DoChildren
    | SizeOfE _ | AlignOfE _ -> Cil.SkipChildren
    | _ -> Cil.DoChildren
  method! vinit x offset init =
    (match init with SingleInit e -> warn_about_an_object (Var x, offset) e.eloc | CompoundInit _ -> ()) ;
    Cil.DoChildren
  method! vinst instruction =
    (match instruction with
     | Set (lval, _, place) | Call (Some lval, _, _, place) -> warn_about_an_object lval place
     | Local_init (x, ConsInit _, place) -> warn_about_an_object (Cil.var x) place
     | _ -> ()) ;
    Cil.DoChildren
  method! vassigns _ = Cil.SkipChildren
  method! vterm t =
    match t.term_node, t.term_type with
    | TLval (TMem _, _), Ctype c -> warn_about_a_matrix c t.term_loc ; Cil.DoChildren
    | TLval (TVar { lv_origin = Some x }, _), Ctype c when is_in_memory (Var x) -> warn_about_a_matrix c t.term_loc ; Cil.DoChildren
    | (TSizeOfE _ | TAlignOfE _), _ -> Cil.SkipChildren
    | _ -> Cil.DoChildren
end

let is_in_the_project (place, _) = not (Filepath.is_relative ~base:System_config.Share.libc (Filepos.path place))

let rec is_one_element t =
  match t.term_node with
  | TCast (true, _, element) | Tunion [ element ] -> is_one_element element
  | _ -> not (Logic_const.is_set_type t.term_type)

let misread_annotations = object
  inherit Visitor.frama_c_inplace
  method! vterm t =
    (match t.term_node with
     | Trange (Some _, None) | Trange (None, Some _) when is_in_the_project t.term_loc ->
       warn t.term_loc
         "WP loses the offset in front of a range with one bound, so it reads `p + 3 + (0 ..)` as `p + (0 ..)`; write both bounds, for example \
          `p + (0 .. n - 1)`"
     | _ -> ()) ;
    Cil.DoChildren
  method! vpredicate p =
    (match p.pred_content with
     | Papp ({ l_var_info = { lv_name = "\\subset" } }, _, inner :: _) when not (is_one_element inner) && is_in_the_project p.pred_loc ->
       warn p.pred_loc
         "WP reads \\subset of a set in a \\union as inside one member of the union, which is less than what is written; say it of each element, \
          for example `\\forall integer k; 0 <= k < n ==> \\subset(p + k, s)`"
     | Pobject_pointer (_, t) when Logic_const.is_set_type t.term_type && is_in_the_project p.pred_loc ->
       warn p.pred_loc
         "WP takes \\object_pointer of a range as true whatever the range is; write \\valid_read, or \\object_pointer of one pointer"
     | _ -> ()) ;
    Cil.DoChildren
end

let promises contract = List.concat_map (fun behavior -> List.map snd behavior.b_post_cond) contract.spec_behavior

let contracts = ref []

let remember_the_contracts file =
  contracts := Cil.foldGlobals file (fun found -> function
      | GFun ({ sspec = contract }, _) | GFunDecl (contract, _, _) -> (contract, promises contract) :: found
      | _ -> found) []

let warn_about_dropped_behaviors _ =
  List.iter (fun (contract, before) ->
      let kept = promises contract in
      List.iter (fun promise ->
          let place = promise.ip_content.tp_statement.pred_loc in
          if is_in_the_project place && not (List.memq promise kept) then
            warn place
              "Frama-C drops this clause: it takes a named behavior that promises a NaN or an infinity out of the contract, its other clauses \
               too, and assumes that it never applies; WP cannot prove such a promise: exclude its inputs with a requires clause")
        before)
    !contracts

let rec parts p =
  let under quantifier body = List.map (fun part -> { p with pred_content = quantifier part }) (parts body) in
  match p.pred_content with
  | Pand (left, right) -> parts left @ parts right
  | Pimplies (guard, body) -> under (fun part -> Pimplies (guard, part)) body
  | Pforall (variables, body) -> under (fun part -> Pforall (variables, part)) body
  | _ -> [ p ]

let one_statement_per_quantifier = object
  inherit Visitor.frama_c_inplace
  method! vannotation _ = Cil.SkipChildren
  method! vpredicate _ =
    Cil.DoChildrenPost (fun p ->
        match p.pred_content, parts p with
        | Pforall _, (_ :: _ :: _ as several) -> { p with pred_content = (Logic_const.pands several).pred_content }
        | _ -> p)
end

let correct_program file =
  Visitor.visitFramacFileSameGlobals (addressed_objects :> Visitor.frama_c_visitor) file ;
  Visitor.visitFramacFileSameGlobals (whole_values :> Visitor.frama_c_visitor) file ;
  Visitor.visitFramacFileSameGlobals (misread_annotations :> Visitor.frama_c_visitor) file ;
  Visitor.visitFramacFileSameGlobals (one_statement_per_quantifier :> Visitor.frama_c_visitor) file ;
  Kernel_function.clear_sid_info ()

let () =
  let step = File.register_code_transformation_category in
  let special_floats = step "contract_special_float" in
  Context.register correct_simplifier ;
  File.add_code_transformation_before_cleanup ~before:[ special_floats ] (step "leanc_contracts") remember_the_contracts ;
  File.add_code_transformation_before_cleanup ~after:[ special_floats ] (step "leanc_dropped_behaviors") warn_about_dropped_behaviors ;
  File.add_code_transformation_after_cleanup ~before:[ step "asm contracts" ] (step "leanc") correct_program
