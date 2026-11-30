export const exhibits = [
    {
        id: 'tesseract',
        title: 'Tesseract',
        cell: 'Cube',
        subtitle: 'Eight cubes',
        projection:
            'Move a square in a new direction and it sweeps out a cube. Give a cube one more direction, called w, and it sweeps out a tesseract. Trace the lines joining the two cubes.',
        chamber:
            'Follow the twelve edges of this cube. It is one of eight cubes on the boundary of a tesseract, just as a square is one of six faces on a cube.',
        slice: 'Cut straight across the direction in which the cube was swept. Move the cut from one end to the other. Each cross-section is the same size cube.',
    },
    {
        id: '5-cell',
        title: '5-cell',
        cell: 'Tetrahedron',
        subtitle: 'Five tetrahedra',
        projection:
            'Start with a tetrahedron. Put a fifth corner equally far from all four corners in a new direction. Join it to each one. Every pair of corners now shares an edge.',
        chamber:
            'Four of the five corners make this tetrahedron. Leave out a different corner and you get a different cell. There are five choices.',
        slice: 'At one end the cut touches a single point. Slide toward the other end and that point grows into a tetrahedron. Its four triangular faces keep their shape.',
    },
    {
        id: '16-cell',
        title: '16-cell',
        cell: 'Tetrahedron',
        subtitle: 'Sixteen tetrahedra',
        projection:
            'Put a pair of tips on each of four axes. Choose one tip from each pair and join the four tips. Each choice makes a tetrahedral cell.',
        chamber:
            'This tetrahedron uses one tip from each axis. Each tip has an opposite, so four independent choices give 2 × 2 × 2 × 2 cells.',
        slice: 'Slide from one tip toward the middle. The cut grows into an octahedron with eight triangle faces, then shrinks back to a point at the opposite tip.',
    },
    {
        id: '120-cell',
        title: '120-cell',
        cell: 'Dodecahedron',
        subtitle: '120 dodecahedra',
        projection:
            'Pick out a pentagon in this lattice. Twelve pentagons enclose one chamber, a dodecahedron. In four dimensions 120 such chambers fit together into one closed boundary.',
        lens: 'Look through the pentagonal window of the outer dodecahedron. This view places the projection point just beyond that cell. The other 119 chambers crowd inside its outline. Orbit to follow a corridor of pentagons.',
        chamber:
            'Count five edges around one face. There are twelve of these pentagons on this chamber. Each face is shared with the chamber on its other side.',
        slice: 'Sweep a flat three-dimensional cut through the chambers. Each edge of the slice traces where the cut passes through a pentagon. Watch corners appear and disappear.',
    },
];
export const scenes = ['projection', 'chamber', 'slice'];
export const beatSeconds = 13;

export const viewsFor = (e) => (e.lens ? ['projection', 'lens', 'chamber', 'slice'] : scenes);
