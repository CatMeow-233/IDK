#include <assert.h>
#include <stdlib.h>
#include "leanc.h"
#include "m.h"
int main(void)
{
    struct json inner[2] = {{.kind = JSON_NUMBER}, {.kind = JSON_STRING, .as.string = "x"}};
    inner[0].as.number = nondet_long();
    struct json outer[2] = {{.kind = JSON_ARRAY, .as.array = {inner, 2}}, {.kind = JSON_NULL}};
    struct json all = {.kind = JSON_ARRAY, .as.array = {outer, 2}};
    size_t depth = json_depth(&all);
    LEANC_REACH("measured");
    assert(depth == 2);
    return 0;
}
