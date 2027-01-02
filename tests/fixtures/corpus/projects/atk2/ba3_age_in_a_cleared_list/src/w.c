#include <stdlib.h>
#include <string.h>
#include <stdio.h>
#include "w.h"
unsigned people_first(size_t count, size_t which)
{
    struct person *people = calloc(count, sizeof *people);
    if (!people) return 0;
    people->age = 7;
    struct view view = {people[which].name};
    strcat(view.name, "abcd");
    unsigned age = people->age;
    free(people);
    return age;
}
