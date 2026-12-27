#include <assert.h>
#include <stdlib.h>
#include "leanc.h"
#include "m.h"

int main(void)
{
    size_t key_length = nondet_size_t(), i = nondet_size_t();
    uint32_t kind = nondet_uint32_t();
    LEANC_ASSUME(key_length >= 1 && key_length <= 4096 && i < key_length);
    struct session *session = session_new(key_length, kind);
    LEANC_REACH("made");
    if (session != NULL) {
        assert(session->kind == kind);
        assert(session->limit == (kind == KIND_SERVICE ? 1000 : 10));
        assert(session->key[i] == 0);
    }
    free(session);
    return 0;
}
