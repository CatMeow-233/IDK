#line 1 "<builtin-library-__CPROVER_contracts_write_set_havoc_slice>"
typedef struct
{
    __CPROVER_bool is_writable;
    __CPROVER_size_t size;
    void *lb;
    void *ub;
} leanc_assigned_range;

typedef struct
{
    __CPROVER_size_t max_elems;
    leanc_assigned_range *elems;
} leanc_assigned_ranges;

void __CPROVER_contracts_write_set_havoc_slice(leanc_assigned_ranges *set, __CPROVER_size_t idx)
{
__CPROVER_HIDE:;
    leanc_assigned_range range = set->elems[idx];
    if (range.is_writable && range.size > 0) {
        char *begin = range.lb;
        char any_bytes[range.size + 1];
        any_bytes[range.size] = begin[range.size];
        __CPROVER_array_replace(begin, any_bytes);
        __CPROVER_size_t any;
        __CPROVER_assert(
            any >= range.size || begin[any] == any_bytes[any] || begin[any] == (any_bytes[any] != 0),
            "leanc_model: every byte of an __CPROVER_object_upto range is arbitrary");
    }
}
