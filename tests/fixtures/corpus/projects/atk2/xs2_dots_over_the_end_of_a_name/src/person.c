#include "person.h"

void person_shorten(struct person *person)
{
    *(uint32_t *)(person->name + sizeof person->name - 2) = 0x002e2e2eu;
}
