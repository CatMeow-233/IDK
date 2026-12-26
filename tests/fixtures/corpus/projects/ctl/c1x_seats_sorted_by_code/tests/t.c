#include <string.h>
#include "seats.h"

int main(void)
{
    struct seat seats[MAX_SEATS] = {{"b2", 20}, {"a1", 10}, {"c3", 30}};

    seats_sort(seats, MAX_SEATS);
    return strcmp(seats[0].code, "a1") || strcmp(seats[1].code, "b2") || strcmp(seats[2].code, "c3");
}
