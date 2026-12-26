#include <assert.h>
#include <string.h>
#include "leanc.h"
#include "seats.h"

int main(void)
{
    struct seat seats[MAX_SEATS];
    size_t count = nondet_size_t();
    int rows = 0;

    LEANC_ASSUME(count <= MAX_SEATS);
    for (int i = 0; i < MAX_SEATS; i++) {
        seats[i].code[0] = nondet_char();
        seats[i].code[1] = nondet_char();
        seats[i].code[2] = '\0';
        seats[i].code[3] = '\0';
        seats[i].row = nondet_uchar();
        rows += seats[i].row;
    }
    seats_sort(seats, count);
    LEANC_REACH("sorted");
    for (size_t i = 1; i < count; i++)
        assert(strcmp(seats[i - 1].code, seats[i].code) <= 0);
    assert(seats[0].row + seats[1].row + seats[2].row == rows);
    return 0;
}
