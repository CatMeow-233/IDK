#include <string.h>

#include "record.h"

int main(void)
{
    struct record record, zero;

    memset(&record, 'x', sizeof record);
    memset(&zero, 0, sizeof zero);
    record_clear(&record);
    return memcmp(record.name, zero.name, sizeof zero.name) != 0 || record.id != 0 || record.when != 0;
}
