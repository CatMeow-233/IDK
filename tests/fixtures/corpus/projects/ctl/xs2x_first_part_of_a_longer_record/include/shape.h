#ifndef SHAPE_H
#define SHAPE_H

struct shape {
    int kind;
    int id;
};

struct circle {
    int kind;
    int id;
    int radius;
};

void shape_start(struct shape *shape, int kind, int id);
void circle_start(struct circle *circle, int id, int radius);

#endif
