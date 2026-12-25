#include <assert.h>

#include "leanc.h"
#include "person.h"

struct person nondet_person(void);

int main(void)
{
    struct person person = nondet_person();

    LEANC_ASSUME(person.name[69] == 0);
    person_shorten(&person);
    LEANC_REACH("called");
    assert(person.name[69] == 0);
    return 0;
}
