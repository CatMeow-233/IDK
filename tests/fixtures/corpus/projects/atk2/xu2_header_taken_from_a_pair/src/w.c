#include <stdlib.h>
#include <string.h>
#include "w.h"
uint32_t record_open(size_t count, uint32_t word)
{
    struct totals totals = {1, 0, 0};
    *(struct pair *)((char *)&totals + 4) = (struct pair){0, word};
    struct record *records = calloc(count, sizeof *records);
    if (records == NULL) {
        return 0;
    }
    records->size = 5;
    memcpy(records, &totals.count, sizeof totals.count);
    strcpy(records->as.name, "ab");
    uint32_t size = records->size;
    free(records);
    return size;
}
