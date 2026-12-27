#include <stdlib.h>
#include "m.h"

struct session *session_new(size_t key_length, uint32_t kind)
{
    struct session *session = calloc(1, sizeof *session + key_length);
    if (session == NULL)
        return NULL;
    session->kind = KIND_GUEST;
    session->limit = 10;
    if (kind != KIND_GUEST)
        session->kind = kind;
    if (kind == KIND_SERVICE)
        session->limit = 1000;
    return session;
}
