from __future__ import annotations

import pytest
from cbmc_words_support import FIELD, PARAMETER, TYPEDEF, VARIABLE, CbmcReading, cbmc_reading, kept_by_clang

from leanc.backends.cbmc.silent_words import CBMC_DROPPED_WORDS, CBMC_SILENT_WORDS, CBMC_STORAGE_WORDS

SCANNER_WORDS_OF_CBMC_6_6_0 = (
    "_Alignas _Alignof _Atomic _BitInt _Bool _Complex _Decimal128 _Decimal32 _Decimal64 _Float128 _Float128x "
    "_Float16 _Float32 _Float32x _Float64 _Float64x _Generic _Imaginary _Nonnull _Noreturn _Null_unspecified "
    "_Nullable _Static_assert _Thread_local __ALIGNOF__ __CPROVER_Float128 __CPROVER_Float16 __CPROVER_Float64x "
    "__CPROVER_Float80 __CPROVER_ID __CPROVER_array_of __CPROVER_assigns __CPROVER_atomic __CPROVER_bitvector "
    "__CPROVER_bool __CPROVER_catch __CPROVER_decreases __CPROVER_ensures __CPROVER_exists __CPROVER_finally "
    "__CPROVER_fixedbv __CPROVER_floatbv __CPROVER_forall __CPROVER_frees __CPROVER_loop_invariant "
    "__CPROVER_requires __CPROVER_thread_local __CPROVER_throw __CPROVER_try __INTADDR__ __alias__ __align "
    "__aligned __aligned__ __alignof __alignof__ __asm __asm__ __attribute __attribute__ __auto_type __based "
    "__bf16 __builtin_alignof __builtin_bit_cast __builtin_convertvector __builtin_offsetof "
    "__builtin_types_compatible_p __builtin_va_arg __cdecl __cdecl__ __char16_t __char32_t __clrcall __complex "
    "__complex__ __const __const__ __constructor__ __declspec __decltype __destructor__ __except __extension__ "
    "__fallthrough__ __fastcall __finally __float128 __forceinline __fp16 __global_reg __gnu_inline__ "
    "__has_assign __has_copy __has_finalizer __has_nothrow_assign __has_nothrow_constructor __has_nothrow_copy "
    "__has_trivial_assign __has_trivial_constructor __has_trivial_copy __has_trivial_destructor "
    "__has_user_destructor __has_virtual_destructor __if_exists __if_not_exists __imag __imag__ __inline "
    "__inline__ __int128 __int16 __int32 __int64 __int8 __irq __is_abstract __is_base_of __is_class "
    "__is_convertible_to __is_delegate __is_empty __is_enum __is_interface_class __is_pod __is_polymorphic "
    "__is_ref_array __is_ref_class __is_sealed __is_simple_value_class __is_union __is_value_class __label__ "
    "__leave __mode__ __nodiscard__ __noreturn__ __null __nullptr __offsetof__ __packed __packed__ __pragma "
    "__ptr32 __ptr64 __pure __real __real__ __restrict __restrict__ __section__ __signed __signed__ __smc "
    "__softfp __stdcall __svc __svc_indirect __svc_indirect_r7 __thiscall __thread __transparent_union__ __try "
    "__typeof __typeof__ __unaligned __underlying_type __used__ __value_in_regs __vector_size__ __vectorcall "
    "__volatile __volatile__ __w64 __wchar_t __weak __weak__ __writeonly _cdecl _declspec _fastcall _inline "
    "_int64 _stdcall _typeof_unqual _var_arg_typeof alias alignas aligned alignof and and_eq asm auto bool break "
    "case catch char char16_t char32_t class compl const constexpr constructor continue decltype default delete "
    "destructor do double else enum explicit extern fallthrough false float for friend goto if inline int long "
    "mode mutable namespace new nodiscard noexcept noreturn not not_eq nullptr offsetof operator or or_eq packed "
    "private protected public register restrict return section short signed sizeof static static_assert struct "
    "switch template this thread_local throw transparent_union true try typedef typeid typename typeof "
    "typeof_unqual union unsigned used using vector_size virtual void volatile wchar_t weak while xor xor_eq "
).split()
GCC_REFUSED_WORD = "asm"
NAME_SHAPES = [VARIABLE, PARAMETER, FIELD]
CHANGED_WITHOUT_A_MESSAGE = {
    VARIABLE: sorted(CBMC_SILENT_WORDS | {GCC_REFUSED_WORD}),
    PARAMETER: sorted(CBMC_SILENT_WORDS | {GCC_REFUSED_WORD}),
    FIELD: sorted(CBMC_DROPPED_WORDS),
    TYPEDEF: sorted(CBMC_STORAGE_WORDS | {GCC_REFUSED_WORD}),
}


def test_every_listed_word_is_a_scanner_word():
    assert set(SCANNER_WORDS_OF_CBMC_6_6_0) >= CBMC_SILENT_WORDS
    assert SCANNER_WORDS_OF_CBMC_6_6_0 == sorted(set(SCANNER_WORDS_OF_CBMC_6_6_0))


@pytest.mark.usefixtures("needs_cbmc", "needs_clang")
@pytest.mark.parametrize("shape", [*NAME_SHAPES, TYPEDEF])
def test_cbmc_changes_only_the_listed_words_and_asm_where_clang_keeps_a_name(tmp_path, shape):
    changed = [
        word
        for word in SCANNER_WORDS_OF_CBMC_6_6_0
        if kept_by_clang(tmp_path, shape, word) and cbmc_reading(tmp_path, shape, word) is CbmcReading.CHANGED
    ]
    assert changed == CHANGED_WITHOUT_A_MESSAGE[shape]
