#include <assert.h>
#include "leanc.h"
#include "m.h"

static int first_points_of(int grade_number)
{
    switch (grade_number) {
    case 0: return 0;
    case 1: return 50;
    case 2: return 70;
    case 3: return 90;
    }
}

int main(void)
{
    int points = nondet_int();
    LEANC_ASSUME(points >= 0 && points <= 100);
    int found = grade(points);
    LEANC_REACH("graded");
    assert(first_points_of(found) <= points);
    return 0;
}
