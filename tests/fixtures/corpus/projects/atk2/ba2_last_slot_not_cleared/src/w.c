#include <stdlib.h>
#include <string.h>
#include <stdio.h>
#include "w.h"
int slots_reset(struct slot *slots, size_t count)
{
    uint64_t *words = (uint64_t *)slots;
    for (size_t i = 0; i < count * sizeof *slots / sizeof *words - 1; i++) words[i] = 0;
    int used = 0;
    for (size_t i = 0; i < count; i++) used += slots[i].used || slots[i].dirty || slots[i].name != NULL;
    return used;
}
