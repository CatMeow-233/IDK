#include "w.h"
#include <stdio.h>
#include <string.h>
void w_enter(struct w_student *student, const char *name)
{
    strncpy(student->name, name, sizeof student->name);
    student->score = 0;
}
int w_show(const struct w_student *student)
{
    return printf("%s: %d\n", student->name, student->score) < 0 ? -1 : 0;
}
