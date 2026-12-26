#ifndef PERSON_H
#define PERSON_H

#include <stdint.h>

struct person {
    char name[70];
    uint16_t age;
    uint32_t id;
};

void person_shorten(struct person *person);

#endif
