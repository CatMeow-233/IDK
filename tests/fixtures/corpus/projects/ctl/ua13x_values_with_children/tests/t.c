#include "m.h"
int main(void)
{
    struct json inner[2] = {{.kind = JSON_NUMBER, .as.number = 3}, {.kind = JSON_STRING, .as.string = "x"}};
    struct json outer[1] = {{.kind = JSON_ARRAY, .as.array = {inner, 2}}}, all = {.kind = JSON_ARRAY, .as.array = {outer, 1}};
    return json_depth(&all) != 2;
}
