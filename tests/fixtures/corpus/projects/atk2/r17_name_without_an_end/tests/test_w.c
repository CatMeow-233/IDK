#include <string.h>
#include "w.h"
int main(int argc, char **argv)
{
    (void)argc;
    (void)argv;
    struct w_student student;
    w_enter(&student, "ann");
    return w_show(&student);
}
