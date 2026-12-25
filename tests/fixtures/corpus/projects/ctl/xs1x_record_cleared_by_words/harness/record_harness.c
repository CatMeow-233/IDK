#include <assert.h>

#include "leanc.h"
#include "record.h"

struct record nondet_record(void);

int main(void)
{
    struct record record = nondet_record();
    unsigned place = nondet_uint();

    record_clear(&record);
    LEANC_REACH("called");
    assert(record.id == 0 && record.when == 0);
    LEANC_ASSUME(place < sizeof record.name);
    assert(record.name[place] == 0);
    return 0;
}
