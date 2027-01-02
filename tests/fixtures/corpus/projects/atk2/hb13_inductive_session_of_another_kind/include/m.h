#ifndef M_H
#define M_H

#include <stddef.h>
#include <stdint.h>

enum { KIND_GUEST = 1, KIND_SERVICE = 0x53525643 };

struct session {
    uint32_t kind;
    uint32_t limit;
    unsigned char key[];
};

struct session *session_new(size_t key_length, uint32_t kind);

#endif
