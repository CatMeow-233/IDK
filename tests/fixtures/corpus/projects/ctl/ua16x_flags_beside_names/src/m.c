#include "m.h"

int width_of(const struct type *type)
{
    switch (type->kind) {
    case INTEGER: return type->u.integer.is_signed ? -(int)type->u.integer.bytes : (int)type->u.integer.bytes;
    case POINTER: return type->u.target != NULL ? 8 : 0;
    case NAMED: return type->u.name[0];
    }
    return 0;
}
