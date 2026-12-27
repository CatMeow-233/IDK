#include <stdlib.h>
#include <string.h>
#include "w.h"
uint32_t record_open(size_t count, uint32_t word)
{
    struct record *records = calloc(count, sizeof *records);
    if (records == NULL) {
        return 0;
    }
    union { char *at; uint64_t bits; } from, to;
    from.at = records->as.name;
    to.bits = from.bits;
    records->size = 5;
    memcpy(records, &word, sizeof word);
    strcpy(to.at, "ab");
    strcat(to.at, "c");
    uint32_t size = records->size;
    free(records);
    return size;
}
