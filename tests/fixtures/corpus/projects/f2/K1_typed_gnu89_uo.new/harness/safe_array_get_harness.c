/* Trusted CBMC harness for safe_array_get (human-reviewed). */
#include <assert.h>
#include <stdlib.h>

#include "leanc.h"
#include "safe_array.h"

#define MAX_LEN 8

long long nondet_wide(void);

static long long widen(long long v)
{
    return v;
}

int main(void)
{
    int storage[MAX_LEN];
    int snapshot[MAX_LEN];
    size_t k;
    size_t len;
    long long raw;
    size_t idx;
    const int *arr;
    int out_cell;
    int out_before;
    int *out;
    int rc;
    for (k = 0; k < MAX_LEN; k++) {
        storage[k] = nondet_int();
        snapshot[k] = storage[k];
    }

    len = nondet_size_t();
    raw = widen(nondet_wide());
    LEANC_ASSUME(raw >= 0);
    idx = (size_t)raw;
    LEANC_ASSUME(len <= MAX_LEN);

    arr = nondet_bool() ? NULL : storage;
    out_cell = nondet_int();
    out_before = out_cell;
    out = nondet_bool() ? NULL : &out_cell;

    rc = safe_array_get(arr, len, idx, out);
    LEANC_REACH("after_call");

    assert(rc == SAFE_ARRAY_OK || rc == SAFE_ARRAY_ERR_NULL || rc == SAFE_ARRAY_ERR_RANGE);
    if (arr == NULL || out == NULL) {
        LEANC_REACH("null_input");
        assert(rc == SAFE_ARRAY_ERR_NULL);
    } else if (idx >= len) {
        LEANC_REACH("out_of_range");
        assert(rc == SAFE_ARRAY_ERR_RANGE);
        assert(out_cell == out_before);
    } else {
        LEANC_REACH("in_range");
        assert(rc == SAFE_ARRAY_OK);
        assert(out_cell == storage[idx]);
    }
    for (k = 0; k < MAX_LEN; k++) {
        assert(storage[k] == snapshot[k]);
    }
    return 0;
}
