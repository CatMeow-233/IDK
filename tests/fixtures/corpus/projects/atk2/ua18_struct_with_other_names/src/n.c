#include "m.h"

struct label {
    int number;
};

const struct label *read_label(const struct scope *outer)
{
    if (outer->by_number)
        return outer->key.label->number > 0 ? outer->key.label : NULL;
    return outer->key.label;
}
