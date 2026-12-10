class FootballGoal {
    constructor(scene, {
        x = 2250,
        y = 820,
        texture = 'FootballGoal',
        scaleX = 0.25,
        scaleY = 0.20,
        depth = 12
    } = {}) {
        this.scene = scene;

        // Matter places a fromVerts body around the polygon's center of mass.
        // Compensate for it so the collider stays aligned with the source image.
        const textureWidth = 794;
        const textureHeight = 963;
        const colliderShiftLeft = 40;
        const colliderLiftY = 45;
        const frameVertices = [
            { x: 93.75, y: 15 },
            { x: 160, y: 13.75 },
            { x: 432.5, y: 247.5 },
            { x: 741.25, y: 920 },
            { x: 695, y: 920 },
            { x: 406.25, y: 276.25 }
        ];

        // Vertical scoring sensor just behind the front goal post.
        const sensorLeft = 170;
        const sensorRight = 250;
        const sensorTop = 75;
        const sensorBottom = textureHeight;
        const interpolateY = (start, end, targetX) => (
            start.y + (end.y - start.y) *
                (targetX - start.x) / (end.x - start.x)
        );
        // The separate upper post follows the sprite coordinates directly.
        // The legacy frame correction below belongs only to the large frame.
        const postColliderEndX = sensorRight;
        const basePostColliderVertices = [
            frameVertices[0],
            frameVertices[1],
            {
                x: postColliderEndX,
                y: interpolateY(
                    frameVertices[1],
                    frameVertices[2],
                    postColliderEndX
                )
            },
            {
                x: postColliderEndX,
                y: interpolateY(
                    frameVertices[0],
                    frameVertices[5],
                    postColliderEndX
                )
            }
        ];
        const postColliderVertices = basePostColliderVertices;
        const frameOuterSeam = {
            x: postColliderVertices[2].x + colliderShiftLeft,
            y: postColliderVertices[2].y + colliderLiftY
        };
        const frameInnerSeam = {
            x: postColliderVertices[3].x + colliderShiftLeft,
            y: postColliderVertices[3].y + colliderLiftY
        };
        const remainingFrameVertices = [
            frameOuterSeam,
            frameVertices[2],
            frameVertices[3],
            frameVertices[4],
            frameVertices[5],
            frameInnerSeam
        ];
        // Matter decomposes the remaining concave frame into compound parts.
        // This is the resulting compound center, not the polygon centroid.
        const frameCenter = {
            x: 463.31254701002166,
            y: 405.34313317324234
        };
        const postColliderCenter =
            Phaser.Physics.Matter.Matter.Vertices.centre(postColliderVertices);
        this.bodyOffsetX = (
            frameCenter.x - colliderShiftLeft - textureWidth * 0.62
        ) * scaleX;
        this.bodyOffsetY = (
            frameCenter.y - colliderLiftY - textureHeight / 2
        ) * scaleY;
        this.postColliderOffsetX = (
            postColliderCenter.x - textureWidth * 0.62
        ) * scaleX;
        this.postColliderOffsetY = (
            postColliderCenter.y - textureHeight / 2
        ) * scaleY;
        this.goalLineOffsetX = (
            sensorLeft - textureWidth * 0.62
        ) * scaleX;
        this.goalLineX = x + this.goalLineOffsetX;
        this.sensorOffsetX = (
            (sensorLeft + sensorRight) / 2 - textureWidth * 0.62
        ) * scaleX;
        this.sensorOffsetY = (
            (sensorTop + sensorBottom) / 2 - textureHeight / 2
        ) * scaleY;

        this.sprite = scene.matter.add.image(
            x + this.bodyOffsetX,
            y + this.bodyOffsetY,
            texture,
            null,
            {
                isStatic: true,
                isSensor: false,
                friction: 0.1,
                restitution: 0,
                frictionStatic: 0.5,
                density: 0.001,
                slop: 0.05,
                ignoreGravity: false,
                frictionAir: 0.01,
                sleepThreshold: 60,

                shape: {
                    type: 'fromVerts',
                    verts: remainingFrameVertices
                },

                collisionFilter: {
                    group: 0,
                    category: 1,
                    mask: 0xffffffff
                }
            }
        );

        this.sprite
            .setName('FootballGoal')
            .setAlpha(1)
            .setDepth(depth)
            .setScale(scaleX, scaleY)
            .setAngle(0)
            .setVisible(true)
            .setBlendMode(0)
            .setScrollFactor(1, 1)
            .setOrigin(
                (frameCenter.x - colliderShiftLeft) / textureWidth,
                (frameCenter.y - colliderLiftY) / textureHeight
            )
            .setFlipX(false)
            .setFlipY(false);

        this.postCollider = scene.matter.add.fromVertices(
            x + this.postColliderOffsetX,
            y + this.postColliderOffsetY,
            postColliderVertices,
            {
                label: 'FootballGoalPostCollider',
                isStatic: true,
                isSensor: false,
                friction: 0.1,
                restitution: 0,
                frictionStatic: 0.5,
                density: 0.001,
                slop: 0.05,
                frictionAir: 0.01,
                sleepThreshold: 60,
                collisionFilter: {
                    group: 0,
                    category: 1,
                    mask: 0xffffffff
                }
            },
            false,
            0.01,
            10
        );
        Phaser.Physics.Matter.Matter.Body.scale(
            this.postCollider,
            scaleX,
            scaleY
        );
        this.postCollider.dealsImpactDamage = false;

        this.sensor = scene.matter.add.rectangle(
            x + this.sensorOffsetX,
            y + this.sensorOffsetY,
            (sensorRight - sensorLeft) * scaleX,
            (sensorBottom - sensorTop) * scaleY,
            {
                label: 'FootballGoalSensor',
                isStatic: true,
                isSensor: true,
                collisionFilter: {
                    group: 0,
                    category: 1,
                    mask: 0xffffffff
                }
            }
        );
        this.sensor.dealsImpactDamage = false;
    }

    setPosition(x, y) {
        this.sprite.setPosition(
            x + this.bodyOffsetX,
            y + this.bodyOffsetY
        );
        Phaser.Physics.Matter.Matter.Body.setPosition(this.sensor, {
            x: x + this.sensorOffsetX,
            y: y + this.sensorOffsetY
        });
        Phaser.Physics.Matter.Matter.Body.setPosition(this.postCollider, {
            x: x + this.postColliderOffsetX,
            y: y + this.postColliderOffsetY
        });
        this.goalLineX = x + this.goalLineOffsetX;
        return this;
    }

    getBallGoalState(ballBody) {
        if (!ballBody?.bounds || !ballBody?.position) return null;

        const state = {
            left: ballBody.bounds.min.x,
            right: ballBody.bounds.max.x,
            top: ballBody.bounds.min.y,
            centerY: ballBody.position.y
        };
        return Object.values(state).every(Number.isFinite) ? state : null;
    }

    hasBallCrossedLine(previous, ballBody) {
        const current = this.getBallGoalState(ballBody);
        if (!previous || !current || !this.sensor) return false;

        const previousEdge = previous.left;
        const currentEdge = current.left;
        const crossedLine = previousEdge < this.goalLineX &&
            currentEdge >= this.goalLineX;
        if (!crossedLine) return false;

        const progress = (this.goalLineX - previousEdge) /
            (currentEdge - previousEdge);
        const topAtLine = previous.top +
            (current.top - previous.top) * progress;
        const centerYAtLine = previous.centerY +
            (current.centerY - previous.centerY) * progress;

        return topAtLine >= this.sensor.bounds.min.y &&
            centerYAtLine <= this.sensor.bounds.max.y;
    }

    destroy() {
        if (this.sensor) {
            this.scene.matter.world.remove(this.sensor);
            this.sensor = null;
        }
        if (this.postCollider) {
            this.scene.matter.world.remove(this.postCollider);
            this.postCollider = null;
        }
        this.sprite.destroy();
    }
}
